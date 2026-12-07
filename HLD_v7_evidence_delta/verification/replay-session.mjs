// Reconstruct one recorded mother's Solver conversation. No tools are executed.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {zstdDecompressSync} from 'node:zlib';
import {deriveEventMessage,foldSurface} from '@deepseek-ai/dsh-session';
import {evidenceMessage,projectEvidenceIndex,RUNTIME_POINTER} from '../src/evidence-delivery.mjs';
import {compactDeliveredEvent,indexNativeReceipts} from '../src/receipt-history.mjs';

function decode(input) {
  const frames=[];
  for(let pos=0;pos<input.length;) {
    const {buffer,engine}=zstdDecompressSync(input.subarray(pos),{info:true});
    assert.ok(engine.bytesWritten);
    pos+=engine.bytesWritten;
    frames.push(buffer);
  }
  return Buffer.concat(frames).toString('utf8').trimEnd().split('\n').map(JSON.parse);
}
const [inputPath,frequencyPath,archivePath,task]=process.argv.slice(2);
const input=readFileSync(inputPath), [header,...events]=decode(input);
assert.equal(header.version,4);
const archive=JSON.parse(readFileSync(archivePath,'utf8'))[task];
assert.ok(archive);
const receipts=archive.rows.map(([id,callId,turn,tool,time])=>({id,callId,turn,tool,time:Date.parse(time),
  rawRef:'native DSH call '+callId}))
  .sort((a,b)=>a.time-b.time);
const archiveIds=new Set(archive.archive_ids), retired=new Map();
let receiptCursor=0;
const frequencies=new Map(), replacements=new Map(), panels=new Map(), consumed=new Set();
const session={surface:{nodes:[]},seq:0,eventAt:seq=>panels.get(seq)??events[seq]};
const entry={agent:{session}}, blocks=m=>m.content.map(b=>b.type==='text'?b.text:JSON.stringify(b));
function count(text,side) {
  let counts=frequencies.get(text);
  if(!counts){counts=[0,0,0];frequencies.set(text,counts);}
  counts[side]++;
}
const report={session_sha256:createHash('sha256').update(input).digest('hex'),solver_responses:0,
  archived_solver_input:0,usage_missing:0,compactions:0,snapshots:0,updates:0,
  historical_history_calls:0,delivered_rows:0,verified_decisions:0,
  journal_sha256:archive.journal_sha256,retrievable_receipts:receipts.length,
  retired_native_results:0,retired_history_pages:0,retired_receipt_blocks:0,same_step_summaries:0,
  max_retirement_id_distance:0,empty_evidence_decisions:0};
let latest,slot,start,schema;
let lastDecoded;
for(const event of events) {
  if(event.type==='step/start'){start=event.seq;slot=undefined;}
  if(event.type==='compaction/summary')report.compactions++;
  if(event.type==='tool/call'&&event.data.name==='kz_history')report.historical_history_calls++;
  if(event.type==='request/header')schema=JSON.stringify(event.data.header.tools??[]);
  if(event.type==='user/message'){
    const m=event.data;
    if(m.source.kind==='runtime-context'){
      const kz=m.source.sections?.find(s=>s.name==='kz:evidence');
      if(kz){
        assert.equal(m.content.length,1);assert.ok(m.content[0].text.includes(kz.text));
        latest=kz.text;slot=event.seq;
        replacements.set(slot,[m.content[0].text.replace(kz.text,RUNTIME_POINTER)]);
      }
    }
    if(m.source.kind==='kz-state-update'){
      latest=m.content[0].text.slice(m.content[0].text.indexOf('\n')+1);slot=event.seq;
      replacements.set(slot,[]);
    }
  }
  if(event.type!=='assistant/message')continue;
  assert.ok(latest);assert.ok(schema);
  const surface=foldSurface(events.slice(0,event.seq));
  session.surface.nodes=surface.nodes.filter(n=>n<start);session.seq=start;
  if(events.slice(start,event.seq).some(e=>e.type==='compaction/summary'))report.same_step_summaries++;
  while(receiptCursor<receipts.length && receipts[receiptCursor].time<=events[start].time)receiptCursor++;
  // Mother buildContext sorts *all* live E rows (including job/Critic rows)
  // numerically, then discards the oldest display rows. A nonempty panel
  // therefore gives the latest allocated ID at this decision. The candidate
  // can bind ordinary calls only to its most recent 64 in-memory E records.
  const panel=JSON.parse(latest);
  const latestId=Number(panel.evidence?.at(-1)?.id?.slice(1)??0);
  if(!latestId)report.empty_evidence_decisions++;
  const available=indexNativeReceipts(receipts.slice(0,receiptCursor).filter(row=>{
    const distance=latestId-Number(row.id.slice(1));
    return distance>=0&&distance<64;
  }));
  const lastAnswer=session.surface.nodes.findLast(n=>events[n].type==='assistant/message'&&!events[n].data.interrupted);
  for(const n of session.surface.nodes){
    if(lastAnswer===undefined||n===lastAnswer)break;
    if(n>lastAnswer||retired.has(n)||events[n].surfaceOp!=='append')continue;
    const panelEvent=panels.get(n);
    const source=panelEvent??events[n];
    const origin=source.sourceEventSeqs?.length===1?events[source.sourceEventSeqs[0]]:null;
    const compact=compactDeliveredEvent(source,origin,available,id=>archiveIds.has(id));
    if(!compact)continue;
    if(panelEvent){
      report.retired_receipt_blocks++;
      const prior=replacements.get(n);
      retired.set(n,[...prior.slice(0,prior.length-source.data.content.length),...blocks(compact)]);
    }else{
      report.retired_native_results++;
      if(origin.data.name==='kz_history')report.retired_history_pages++;
      else{
        const id=compact.content[0].text.match(/^Archived receipt E(\d+)\./u);
        assert.ok(id);
        const distance=latestId-Number(id[1]);
        assert.ok(distance>=0&&distance<64);
        report.max_retirement_id_distance=Math.max(distance,report.max_retirement_id_distance);
      }
      retired.set(n,blocks(compact));
    }
  }
  const msg=evidenceMessage(entry,latest,p=>({...p,role:'user',id:'replay-'+event.seq}));
  if(msg){
    assert.ok(surface.nodes.includes(slot),'Updated panel must occupy a real visible source slot');
    panels.set(slot,{type:'user/message',data:msg,seq:slot,surfaceOp:'append'});
    replacements.set(slot,[...(replacements.get(slot)??[]),...blocks(msg)]);
    const delta=msg.source.summary==='KZ panel changes';
    if(delta)report.updates++;else report.snapshots++;
    const payload=JSON.parse(msg.content[0].text.split('\n').slice(1).join('\n'));
    if(!delta)lastDecoded=payload;
    else{
      if(payload.evidence_window){
        const {keep,append}=payload.evidence_window;
        const old=lastDecoded.evidence.slice(-keep.length);
        assert.deepEqual(old.map(e=>e.id),keep);lastDecoded.evidence=[...old,...append];
      }
      if(payload.route_progress){
        const {id,executions,progress_signal,abandon_when}=payload.route_progress;
        const active=lastDecoded.semantic_planner.active_route;
        assert.equal(active.id,id);assert.equal(active.progress_signal,progress_signal);
        assert.equal(active.abandon_when,abandon_when); active.executions=executions;
      }
      for(const key of payload.remove)delete lastDecoded[key];
      Object.assign(lastDecoded,payload.replace);
    }
    if(msg.content[1]){
      const rows=JSON.parse(msg.content[1].text.split('\n').slice(1).join('\n'));
      for(const row of rows){assert.ok(!consumed.has(row.id));consumed.add(row.id);report.delivered_rows++;}
    }
  }
  assert.deepEqual(lastDecoded,projectEvidenceIndex(panel));
  for(const row of panel.evidence??[])assert.ok(consumed.has(row.id));
  report.verified_decisions++;
  for(const seq of surface.nodes){
    const m=deriveEventMessage(events[seq],surface.projectedMessages);
    if(!m)continue;
    const original=blocks(m);
    for(const s of original)count(s,0);
    for(const s of replacements.get(seq)??original)count(s,1);
    for(const s of retired.get(seq)??replacements.get(seq)??original)count(s,2);
  }
  for(const side of [0,1,2])count(schema,side);
  report.solver_responses++;
  const u=event.data.usage;
  if(u)report.archived_solver_input+=(u.inputTokens??0)+(u.cacheReadTokens??0)+(u.cacheWriteTokens??0);
  else report.usage_missing++;
}
assert.equal(report.verified_decisions,report.solver_responses);
// Same-step retry restoration is covered by the native regression, not this archive.
assert.equal(report.same_step_summaries,0);
writeFileSync(frequencyPath,JSON.stringify([...frequencies]));
console.log(JSON.stringify(report));
