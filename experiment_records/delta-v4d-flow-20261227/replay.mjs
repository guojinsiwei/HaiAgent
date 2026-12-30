// Host-local only. Pipe private panel strings to the local tokenizer, never to SSH.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {zstdDecompressSync} from 'node:zlib';
import {foldSurface} from '/EXAMPLE_WORKSPACE/delta2-evo-pilot-20261214/assets/kz/node_modules/@deepseek-ai/dsh-session/lib/index.js';
/*INCLUDE*/
const sha=x=>createHash('sha256').update(x).digest('hex');
const isPanel=m=>m?.source?.kind==='kz-state-update';
function decode(prior,m) {
  const s=m.content[0].text;
  const v=JSON.parse(s.slice(s.indexOf('\n')+1));
  return m.source.summary==='Full KZ panel'?v:decodePanelDelta(prior,v);
}
function replay([dir,hash]) {
  assert.ok(fs.realpathSync(dir).startsWith(process.cwd()+'/'));
  assert.ok(sha(fs.readFileSync(dir+'/official.json'))===hash);
  const files=fs.globSync('audit/device/home/sessions/*/*/session.v4.jsonl.zstd',{cwd:dir});
  assert.equal(files.length,1);
  const file=path.join(dir,files[0]);
  assert.ok(fs.realpathSync(file).startsWith(fs.realpathSync(dir)+'/'));
  const buf=fs.readFileSync(file);
  const [header,...events]=frames(buf);
  assert.equal(header.version,4);
  const overlays=new Map(),texts=new Map();
  const row={session:sha(buf),requests:0,checked:0,folds:0,input:0,rawEvidence:0,
    lost:0,events:events.length,anchors:0,maxActive:0,compactions:0,extra:0};
  // A one-for-one replacement has the same position in the surface. Retain the
  // historical seq for compaction boundaries. Only the first block may differ.
  const session={surface:{nodes:[]},isOwnSeq:()=>true,
    eventAt(seq) {
      const e=events[seq];
      if(e?.type!=='user/message'||!isPanel(e.data))return e;
      const m=e.data, replacement=overlays.get(m.id);
      if(!replacement)return e;
      return {...e,data:{...m,source:replacement.source,content:[replacement.content[0],...m.content.slice(1)]}};
    },
    append(type,m,{surfaceOp,sourceEventSeqs}) {
      assert.equal(type,'user/message');
      const seq=surfaceOp.startSeq;
      assert.ok(seq===surfaceOp.endSeq && sourceEventSeqs.length===1 && sourceEventSeqs[0]===seq);
      assert.ok(events[seq].data.id===m.id && session.surface.nodes.includes(seq));
      assert.equal(events[seq].data.content.length,1);
      overlays.set(m.id,m);
    }};
  const entry={agent:{session},solverFlow:true};
  row.manual=0;row.slim=0;row.active=0;row.complete=0;row.manualOld=0;row.manualNew=0;
  function sync(seq) {
    const surface=foldSurface(events.slice(0,seq));
    assert.equal(surface.projectedMessages.size,0);
    session.surface.nodes=surface.nodes;
  }
  function count(text,arm) {
    if(!texts.has(text)) texts.set(text,[0,0]);
    texts.get(text)[arm]++;
  }
  let state, newStep=false;
  for (const e of events) {
    if(e.type==='compaction/end')row.compactions++;
    if(e.type==='step/start')newStep=true;
    const original=e.data;
    const fresh=e.type==='user/message' && e.surfaceOp==='append' && isPanel(original);
    const request=e.type==='assistant/message' && e.surfaceOp==='append';
    if(!fresh && !request)continue;
    sync(e.seq);
    if(newStep) {
      const result=foldDeliveredPanels(entry);
      row.folds+=result?.retired??0;
      newStep=false;
    }
    if(fresh) {
      state=decode(state,original);
      const view=solverView(state);
      const next=panelMessage(entry,JSON.stringify(view),a=>({...a,id:original.id}),
        entry.panelChain?.current===JSON.stringify(view));
      entry.lastEvidencePanel=JSON.stringify(state);
      assert.ok(next);
      if(next.source.summary==='Full KZ panel')row.anchors++;
      overlays.set(original.id,next);
      continue;
    }
    let latest, active=0, originalActive;
    for(const seq of session.surface.nodes) {
      const x=events[seq];
      if(x.type==='system/message') {
        for(const block of x.data.message.content) if(block.text?.includes(beforeGuide)){
          count(block.text,0);count(block.text.replace(beforeGuide,()=>afterGuide),1);row.manual++;
        }
      }
      if(x.type!=='user/message'||!isPanel(x.data))continue;
      const m=x.data,n=session.eventAt(seq).data;
      count(m.content[0].text,0);count(n.content[0].text,1);
      if(m.content.length>1)row.rawEvidence++;
      assert.deepEqual(m.content.slice(1),n.content.slice(1));
      if(m.source.summary==='Full KZ panel'||originalActive)originalActive=decode(originalActive,m);
      if(isPanel(n)) {
        active++;
        if(n.source.summary==='Full KZ panel'||latest)latest=decode(latest,n);
      }
    }
    row.maxActive=Math.max(row.maxActive,active);
    if(active>2)row.extra++;
    if(originalActive) {
      assert.deepEqual(originalActive,state);
      assert.deepEqual(latest,solverView(originalActive));
      if(JSON.stringify(latest)!==JSON.stringify(originalActive))row.slim++;
      for(const field of ['task','evidence','repair_focus','route_action','subgoals','subgoal_controller','completion','error_routes','delivery','structured','monitor','advice','notices','budget'])assert.deepEqual(latest[field],originalActive[field]);
      if(originalActive.semantic_planner?.active_route)row.active++;
      for(const field of ['active_route','pending','phase','last_error'])assert.deepEqual(latest.semantic_planner?.[field],originalActive.semantic_planner?.[field]);
      assert.deepEqual(latest.exploration?.results,originalActive.exploration?.results);
      assert.deepEqual(latest.exploration?.feedback,originalActive.exploration?.feedback);
      if(originalActive.exploration?.active)assert.deepEqual(latest.exploration,originalActive.exploration);
      if(originalActive.completion?.gaps?.length)row.complete++;
      for(const field of ['semantic_planner','exploration','memories','memory_action_contract','recovery_clock','background_jobs']){
        if(JSON.stringify(latest[field])===JSON.stringify(originalActive[field]))continue;
        const a=panelPage(entry,{section:field}),parts=[a.text];let page=a;
        while(page.next_offset!==null) {page=panelPage(entry,{section:field,offset:page.next_offset,revision:a.revision});parts.push(page.text);}
        assert.deepEqual(JSON.parse(parts.join('')),originalActive[field]);
      }
      row.checked++;
    } else {
      row.lost++;
      assert.ok(!latest || JSON.stringify(latest)===JSON.stringify(state));
    }
    row.requests++;
    const u=e.data.usage;
    if(u)row.input+=u.inputTokens+(u.cacheReadTokens??0)+(u.cacheWriteTokens??0);
  }
  return [row,[...texts]];
}
for(const [i,pair] of jobs.entries()) {
  try {process.stdout.write(JSON.stringify(replay(pair))+'\n');}
  catch(err) {
    // Never expose a task, content or asserting values in diagnostics.
    const where=String(err.stack).split('\n').filter(x=>x.startsWith('    at ')).slice(0,4).map(x=>x.slice(-85));
    process.stdout.write(JSON.stringify([{failed:i,code:err.code??err.name,where},[]])+'\n');
  }
}
