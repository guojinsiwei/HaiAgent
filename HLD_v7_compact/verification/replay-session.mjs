// Read-only replay of a frozen DSH v4 session. Run once per archived trial:
// node --loader ../HLD_cli/scripts/offline-dependency-loader.mjs verification/replay-session.mjs <session.v4.jsonl.zstd>
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync} from 'node:fs';
import {zstdDecompressSync} from 'node:zlib';
import {deriveEventMessage, foldSurface} from '@deepseek-ai/dsh-session';
import {panelMessage} from '../src/panel-updates.mjs';

function decodeFrames(input) {
  const chunks = [];
  for (let pos=0; pos<input.length;) {
    const {buffer,engine} = zstdDecompressSync(input.subarray(pos),{info:true});
    assert.ok(engine.bytesWritten>0);
    chunks.push(buffer);
    pos+=engine.bytesWritten;
  }
  return Buffer.concat(chunks).toString('utf8').trimEnd().split('\n').map(JSON.parse);
}

const size = m => m.content.reduce((n,b)=>n+(b.type==='text'?b.text.length:JSON.stringify(b).length),0);
const input = readFileSync(process.argv[2]);
// Optional local tokenizer input. Keep the strings private to the operator's
// scratch directory; only aggregate token counts belong in published receipts.
const countPath=process.argv[3], frequencies=new Map(), replacementBlocks=new Map();
const blocks=m=>m.content.map(b=>b.type==='text'?b.text:JSON.stringify(b));
function count(text,side) {
  const counts=frequencies.get(text)??[0,0];
  counts[side]++;
  frequencies.set(text,counts);
}
let schemaText;
const [header,...events] = decodeFrames(input);
assert.equal(header.version,4);
const replaced = new Map(), sentPanels = new Map();
const session = {surface:{nodes:[]},eventAt:seq=>sentPanels.get(seq)};
const entry = {agent:{session}};
let inputChars=0,candidateChars=0,schemas=0,requests=0,full=0,updates=0,unchanged=0,verified=0;
let windowUpdates=0,referencedRows=0;
let routeProgressUpdates=0;
let latest,sourceSeq,stepStart,toolSchemaChars=0,observedInputTokens=0;
for (const event of events) {
  if(event.type==='step/start') {
    sourceSeq=undefined;
    stepStart=event.seq;
  }
  if(event.type==='request/header') {
    schemaText=JSON.stringify(event.data.header.tools??[]);
    toolSchemaChars=schemaText.length;
  }
  if(event.type==='user/message') {
    const m=event.data;
    if(m.source.kind==='runtime-context') {
      const kz=m.source.sections?.find(s=>s.name==='kz:evidence');
      if(kz) {
        assert.equal(m.content.length,1);
        assert.ok(m.content[0].text.includes(kz.text));
        latest=kz.text;
        sourceSeq=event.seq;
        // Charge a short pointer even if native DSH would elide this snapshot
        // entirely. Other runtime sections (including permissions) retain their text.
        replaced.set(event.seq,size(m)-kz.text.length+120);
        if(countPath)replacementBlocks.set(event.seq,[m.content[0].text.replace(kz.text,
          'Current KZ evidence and role state are in the latest KZ panel and its updates.')]);
      }
    } else if(m.source.kind==='kz-state-update') {
      latest=m.content[0].text.slice(m.content[0].text.indexOf('\n')+1);
      sourceSeq=event.seq;
      replaced.set(event.seq,0);
      if(countPath)replacementBlocks.set(event.seq,[]);
    }
  }
  if(event.type!=='assistant/message')continue;
  // Hold compaction boundaries, tool results, summaries, role decisions and
  // completions fixed. No archived commands or model requests are re-issued.
  const surface=foldSurface(events.slice(0,event.seq));
  session.surface.nodes=surface.nodes.filter(s=>s<stepStart);
  assert.ok(latest,'Missing historical V7 panel');
  const msg=panelMessage(entry,latest,p=>({...p,id:'candidate-'+event.seq}));
  if(msg) {
    const slot=sourceSeq??stepStart;
    sentPanels.set(slot,{type:'user/message',data:msg});
    if(msg.source.summary==='KZ panel changes')updates++;else full++;
    // Reconstruct from the messages actually left on the candidate surface.
    let current;
    for(const seq of [...session.surface.nodes,slot]) {
      const message=sentPanels.get(seq)?.data;
      if(!message)continue;
      const value=JSON.parse(message.content[0].text.split('\n').slice(1).join('\n'));
      if(message.source.summary!=='KZ panel changes')current=value;
      else if(current) {
        if(value.route_progress) {
          const progress=value.route_progress;
          assert.deepEqual(Object.keys(progress).sort(),['abandon_when','executions','id','progress_signal']);
          assert.equal(current.semantic_planner.active_route.id,progress.id);
          assert.deepEqual(current.semantic_planner.active_route.progress_signal,progress.progress_signal);
          assert.deepEqual(current.semantic_planner.active_route.abandon_when,progress.abandon_when);
          assert.ok(Number.isSafeInteger(progress.executions)&&progress.executions>=0);
          assert.ok(!Object.hasOwn(value.replace,'semantic_planner')&&!value.remove.includes('semantic_planner'));
          current.semantic_planner.active_route.executions=progress.executions;
          if(seq===slot)routeProgressUpdates++;
        }
        if(value.evidence_window) {
          const {keep,append}=value.evidence_window;
          assert.ok(keep.length && append.length);
          const retained=current.evidence.slice(-keep.length);
          assert.deepEqual(retained.map(row=>row.id),keep);
          assert.ok(!Object.hasOwn(value.replace,'evidence'));
          current.evidence=[...retained,...append];
          if(seq===slot){windowUpdates++;referencedRows+=keep.length;}
        }
        for(const key of value.remove)delete current[key];
        Object.assign(current,value.replace);
      }
    }
    assert.deepEqual(current,JSON.parse(latest));verified++;
    assert.ok(sourceSeq!==undefined,'Unrepresented new panel at a historical non-surface slot');
    replaced.set(slot,(replaced.get(slot)??0)+size(msg));
    if(countPath)replacementBlocks.set(slot,[...replacementBlocks.get(slot)??[],...blocks(msg)]);
  } else unchanged++;
  for(const seq of surface.nodes) {
    const m=deriveEventMessage(events[seq],surface.projectedMessages);
    if(!m)continue;
    inputChars+=size(m);
    candidateChars+=replaced.get(seq)??size(m);
    if(countPath){
      const original=blocks(m);
      for(const text of original)count(text,0);
      for(const text of replacementBlocks.get(seq)??original)count(text,1);
    }
  }
  requests++;
  schemas+=toolSchemaChars;
  if(countPath && schemaText){count(schemaText,0);count(schemaText,1);}
  const usage=event.data.usage;
  if(usage)observedInputTokens+=usage.inputTokens+(usage.cacheReadTokens??0)+(usage.cacheWriteTokens??0);
}
if(countPath)writeFileSync(countPath,JSON.stringify([...frequencies]));
console.log(JSON.stringify({sessionSha256:createHash('sha256').update(input).digest('hex'),requests,
  historicalSolverInputTokens:observedInputTokens,full,updates,unchanged,reconstructed:verified,windowUpdates,referencedRows,routeProgressUpdates,
  schemaChars:schemas,v7InputChars:inputChars+schemas,candidateInputChars:candidateChars+schemas}));
