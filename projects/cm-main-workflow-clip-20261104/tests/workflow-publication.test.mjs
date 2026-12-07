import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {BackgroundWorker} from '../lib/background.mjs';
import {validWorkflowEvidence} from '../lib/registry.mjs';
import {evaluationVersion} from '../lib/coverage.mjs';

const evidence=operations=>({producer:'native_workflow_execution',boundary:'before_solver',stopped_before_gui:true,completed:true,operations});
function fixture(t,{same=false,aborted=false,changed=true}={}) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'workflow-publication-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const worker=Object.create(BackgroundWorker.prototype);worker.save=()=>{};
  worker.suite={schema_version:1,local_cases:[{case_id:'n',task_id:'normal',kind:'normal',intervention_scope:'workflow'},
    {case_id:'f',task_id:'failure',kind:'failure',intervention_scope:'workflow'}],task_cases:[{case_id:'t',task_id:'heldout'}]};
  const job={workflow_changed:changed,status:'running',attempts:[]};
  for(let index=0;index<2;index++)for(const side of ['baseline','candidate']) {
    const wf=evidence(side==='candidate'&&!same?[{role:'monitor'}]:[]);
    if(aborted&&side==='candidate')wf.completed=false;
    const filename=`${index}-${side}.json`;
    fs.writeFileSync(path.join(dir,filename),JSON.stringify({producer:'production_gate',accepted:true,false_accept:false,quality_score:1,workflow:wf}));
    job.attempts.push({key:`${index}-${side}`,status:'settled',bundle:{gate:{path:filename}}});
  }
  return {worker,job,dir};
}
test('aborted local graph blocks task interaction even when target role succeeds',t=>{
  const {worker,job,dir}=fixture(t,{aborted:true});assert.equal(worker.localPairsPass(job,dir),false);
  assert.equal(job.status,'rejected');assert.match(job.reason,/task interaction was not launched/);
});
test('unchanged actual graph operations block task interaction for a graph update',t=>{
  const {worker,job,dir}=fixture(t,{same:true});assert.equal(worker.localPairsPass(job,dir),false);
  assert.equal(job.status,'blocked_coverage');
});
test('actual operation difference permits the next evaluation stage',t=>{
  const {worker,job,dir}=fixture(t);assert.equal(worker.localPairsPass(job,dir),true);
});
test('task-experience updates can inherit a graph with identical workflow operations',t=>{
  const {worker,job,dir}=fixture(t,{same:true,changed:false});assert.equal(worker.localPairsPass(job,dir),true);
});
test('workflow operation evidence rejects bookkeeping-only and arbitrary operations',()=>{
  assert.equal(validWorkflowEvidence(evidence([{graph_id:'different'}])),false);
  assert.equal(validWorkflowEvidence(evidence([{role:'solver'}])),false);
  assert.equal(validWorkflowEvidence(evidence([{retrieve:['E1'],for_role:'planner'},{role:'planner'}])),true);
});
test('evaluation pin contains graph including explicit removal',()=>{
  assert.equal(evaluationVersion({id:'a',policy_id:'b',experiences:[],workflow:null}).workflow,null);
});
