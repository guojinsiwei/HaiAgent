// Run on the archive host: node replay-scratch-builds.mjs paired-traces.json
// Only reads fixed receipts. No native action, solver or verifier is invoked.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import {observeDiagnostics} from '../src/diagnostic-feedback.mjs';

const audit=JSON.parse(readFileSync(process.argv[2],'utf8'));
const rows=[];
for(const [name,pair] of Object.entries(audit.pairs)) {
  for(const arm of ['new','v7']) {
    const trial=pair[arm], notices=[];
    const task={state:{observed:0},config:{workspace:'/app'},planner:{queue(){}}};
    const journal=readFileSync(path.join(trial.trial,'agent/live/dsh.jsonl'));
    assert.equal(createHash('sha256').update(journal).digest('hex'),trial.journal_hashes['dsh.jsonl']);
    const calls=new Map(journal.toString('utf8').trim().split('\n').map(s=>JSON.parse(s))
      .filter(e=>e.type==='tool_call').map(e=>[e.callId,e]));
    const files=Object.entries(trial.journal_hashes).filter(([f])=>f.endsWith('.jsonl')&&!['shared.jsonl','dsh.jsonl'].includes(f));
    assert.ok(files.length>0);
    const events=files.flatMap(([file,sha])=>{
      const bytes=readFileSync(path.join(trial.trial,'agent/live/kz',file));
      assert.equal(createHash('sha256').update(bytes).digest('hex'),sha);
      return bytes.toString('utf8').trim().split('\n').map(s=>JSON.parse(s));
    }).sort((a,b)=>a.time.localeCompare(b.time));
    for(const e of events) {
      if(e.event!=='outcome'||!e.evidence)continue;
      const r=e.evidence;
      if(!r.jobStage||r.jobStage==='final')task.state.observed++;
      const call=calls.get(e.callId);
      observeDiagnostics(task,{name:r.tool,callId:e.callId,arguments:call?.input??r.arguments??{}},r);
      if(r.repeatedScratchBuild)notices.push({id:r.id,...r.repeatedScratchBuild});
    }
    rows.push({task:name,arm,outcomes:task.state.observed,notices});
  }
}
console.log(JSON.stringify({paired:rows.length/2,rows}));
