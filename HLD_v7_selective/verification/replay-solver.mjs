// Stream stored observations into the real feedback functions. Commands in journals are data.
import assert from 'node:assert/strict';
import {readdir} from 'node:fs/promises';
import {createReadStream} from 'node:fs';
import {createInterface} from 'node:readline';
import path from 'node:path';
import {observeDiagnostics,scratchFollowup} from '../src/diagnostic-feedback.mjs';
import {extractOutcome} from '../src/terminal.mjs';

async function replay(stream) {
  const summary={}, states=new Map();
  for await(const line of createInterface({input:stream,crlfDelay:Infinity})) {
    if(!line.trim())continue;
    const {trial,row}=JSON.parse(line);
    if(!states.has(trial)) {
      const stats={observations:0,equivalent_probe_receipts:0,probe_redirects:0,explicit_retries_allowed:0,
        runtime_witnesses:0,first_probe_feedback:null,first_runtime_witness:null};
      const planner={active:()=>null,queue:(kind,ids)=>{
        if(kind==='repeated_runtime_diagnostic') {
          stats.runtime_witnesses++;
          stats.first_runtime_witness??=ids;
        }
      }};
      states.set(trial,{state:{observed:0},planner});summary[trial]=stats;
    }
    const task=states.get(trial),stats=summary[trial];
    task.planner.active=()=>row.semanticRoute?{id:row.semanticRoute}:null;
    const call={name:row.tool,callId:row.callId,arguments:row.arguments??{}};
    if(call.name==='bash' && scratchFollowup(task,call,row.before)) {
      stats.probe_redirects++;
      stats.first_probe_feedback??=row.id;
      assert.equal(scratchFollowup(task,call,row.before),null,'A deliberate fresh probe must be admitted');
      stats.explicit_retries_allowed++;
    }
    task.state.observed++;stats.observations++;
    delete row.repeatedScratchProbe;
    if(call.name==='bash') {
      const projection=extractOutcome(call.arguments,{...row,stdout:row.stdout??'',stderr:row.stderr??''});
      row.runtimeProbe=projection.runtimeProbe;row.runtimeProbeDirectories=projection.runtimeProbeDirectories;
      row.reportedDiagnostic=projection.reportedDiagnostic;
      observeDiagnostics(task,call,row);
      if(row.repeatedScratchProbe)stats.equivalent_probe_receipts++;
    }
  }
  return summary;
}

async function* archivedRows(dirs) {
  for(const dir of dirs) {
    const jobs=path.join(dir,'jobs');
    for(const job of (await readdir(jobs)).sort()) {
      const root=path.join(jobs,job);
      for(const trial of await readdir(root,{withFileTypes:true})) {
        if(!trial.isDirectory())continue;
        const kz=path.join(root,trial.name,'agent','live','kz');
        for(const f of (await readdir(kz)).filter(n=>n.endsWith('.jsonl'))) {
          for await(const line of createInterface({input:createReadStream(path.join(kz,f)),crlfDelay:Infinity})) {
            const e=JSON.parse(line);
            if(e.event==='outcome' && e.evidence)yield JSON.stringify({trial:path.basename(dir)+'/'+job,row:e.evidence})+'\n';
          }
        }
      }
    }
  }
}
import {Readable} from 'node:stream';
const dirs=process.argv.slice(2);
console.log(JSON.stringify(await replay(dirs.length?Readable.from(archivedRows(dirs)):process.stdin),null,2));
