// Run against the archived native DSH session.v4.jsonl.zstd files.
// Only panel byte counts and source hashes leave the replay.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {basename,dirname} from 'node:path';
import {zstdDecompressSync} from 'node:zlib';
import {panelMessage} from '../src/panel-updates.mjs';
import {decodePanelDelta} from './decode-panel-delta.mjs';

const bytes=s=>Buffer.byteLength(s,'utf8');
const pointer='Current KZ evidence and role state are in the latest KZ panel and its updates.';
async function run(file) {
  const input=await readFile(file);
  const sessionHash=createHash('sha256').update(input).digest('hex');
  const chunks=[];
  for(let pos=0;pos<input.length;) {
    const result=zstdDecompressSync(input.subarray(pos),{info:true});
    assert.ok(result.engine.bytesWritten>0);
    chunks.push(result.buffer);pos+=result.engine.bytesWritten;
  }
  const reader=Buffer.concat(chunks).toString('utf8').trimEnd().split('\n');
  const nodes=[];
  const events=new Map();
  const entry={agent:{session:{surface:{nodes},eventAt:key=>events.get(key)}}};
  let target=null, reconstructed=null, id=0, latestKind=null;
  const out={trial:basename(file.split('/agent/live/')[0]||dirname(file)),
    session_sha256:sessionHash,solver_steps:0,runtime_snapshots:0,old_notices:0,
    old_runtime_panel_bytes:0,old_notice_bytes:0,new_panel_bytes:0,
    full:0,delta:0,evidence_windows:0,route_progress_updates:0,unchanged:0,compaction_resets:0};
  for(const line of reader) {
    const e=JSON.parse(line);
    if(e.type==='compaction/summary'||e.type==='compaction/prune') {
      // Conservative upper bound on fresh full panels: even an unrelated
      // compaction is treated as loss of the complete historical chain.
      nodes.length=0; events.clear(); reconstructed=null; out.compaction_resets++;
    }
    if(e.type==='step/start') {target=null;latestKind=null;}
    if(e.type==='user/message') {
      const s=e.data.source;
      if(s?.kind==='runtime-context') {
        const section=s.sections.find(v=>v.name==='kz:evidence');
        assert.ok(section,'Expected archived V7 evidence panel');
        out.runtime_snapshots++; out.old_runtime_panel_bytes+=bytes(section.text);
        out.new_panel_bytes+=bytes(pointer);
        target=section.text;
      }
      if(s?.kind==='kz-state-update') {
        const text=e.data.content[0].text;
        assert.ok(text.includes('\n{'));
        target=text.slice(text.indexOf('\n')+1);
        out.old_notices++; out.old_notice_bytes+=bytes(text);
      }
    }
    if(e.type!=='assistant/message') continue;
    assert.ok(target,'Missing panel at Solver response');
    const msg=panelMessage(entry,target,spec=>({...spec,id:'replay-'+(++id)}));
    if(msg) {
      const text=msg.content[0].text;
      out.new_panel_bytes+=bytes(text);
      const data=JSON.parse(text.slice(text.indexOf('\n')+1));
      if(Object.hasOwn(data,'replace')&&Object.hasOwn(data,'remove')) {
        latestKind='delta';
        reconstructed=decodePanelDelta(reconstructed,data);
        if(data.evidence_window)out.evidence_windows++;
        if(data.route_progress)out.route_progress_updates++;
      } else {
        latestKind='full'; reconstructed=data;
      }
      nodes.push(id); events.set(id,{type:'user/message',data:msg});
    } else latestKind='unchanged';
    assert.deepEqual(reconstructed,JSON.parse(target),'Changed or missing Solver evidence');
    out[latestKind]++; out.solver_steps++;
  }
  assert.ok(out.solver_steps>0);
  return out;
}

assert.ok(process.argv.length>2,'Supply one or more native DSH session.v4.jsonl.zstd files.');
for(const file of process.argv.slice(2)) console.log(JSON.stringify(await run(file)));
