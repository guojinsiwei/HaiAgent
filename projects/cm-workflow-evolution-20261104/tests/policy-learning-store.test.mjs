// Synthetic offline provenance/report fixtures exercise contracts, never real-model quality.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {runtimeConfig} from '../cli.mjs';
import {configId} from '../yz_source/src/collaboration-experience.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex'),runtime=hash('offline-policy-test');
const policy=()=>({schema_version:1,rules:[{id:'retain-current-route',target:'memory',
  when:{field:'context.role',op:'eq',value:'solver'},select:{field:'record.same_route',op:'eq',value:true},effect:{priority:4}}]});
function setup(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cm-policy-store-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));const store=new ExperienceStore(path.join(dir,'store'));store.init(runtime);return {dir,store};
}
function proposal(dir,store,{task='offline-train',value=policy(),update=true,mutation=()=>{},inputMutation=()=>{}}={}) {
  const active=store.read().versions[store.read().active];
  const source={taskId:task,halted:'limit',collaborationEvolution:runtimeConfig(active,'enforce'),
    events:[{type:'role_applied',role:'planner',step:0},{type:'halt',reason:'limit',step:1}],evidence:{}};
  const meta=store.ingest(JSON.stringify(source),'production_snapshot');
  const response={experiences:[],retire_ids:[],reason:'Synthetic source shows route-relevant memory losing priority',
    ...(update?{execution_policy:value,policy_sources:[{task_id:task,snapshot_sha256:meta.snapshot_sha256,event_indices:[0],evidence_ids:[],outcome:'unknown'}]}:{})};
  mutation(response);
  const input={source_sha256:meta.snapshot_sha256,task:{taskId:task},existing_experiences:active.experiences,
    existing_execution_policy:active.execution_policy??null,events:source.events.map((value,index)=>({value,index})),evidence:[]};
  inputMutation(input);
  const request=JSON.stringify({messages:[{role:'user',content:JSON.stringify(input)}]}),raw=JSON.stringify(response);
  const request_path=path.join(dir,hash(request)+'.json'),response_path=path.join(dir,hash(raw)+'.txt');fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
  return {source_sha256:meta.snapshot_sha256,...response,analysis:{provenance:'real_model',request_sha256:hash(request),response_sha256:hash(raw),request_path,response_path}};
}
function report(dir,store,candidate,{scope='execution_policy'}={}) {
  const root=path.join(dir,'report-'+candidate.id);fs.mkdirSync(root);const parent=store.read().versions[candidate.parent];
  const save=(name,value)=>{const bytes=JSON.stringify(value);fs.writeFileSync(path.join(root,name),bytes);return {path:name,sha256:hash(bytes)};};
  function arm(id,tag,input,version,score,task) {
    const request=save(id+tag+'.request',{unit_fixture:true,version:version.policy_id}),response=save(id+tag+'.response',{unit_fixture:true,score});
    const gate=save(id+tag+'.gate',{producer:task?'production_task_gate':'production_gate',input_sha256:input.sha256,response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score});
    const ledger=save(id+tag+'.ledger',{provenance:'real_model',settled:true,calls:1,cost:1,model:'offline-unit-fixture',config_sha256:hash('config'),screenshot_sha256:hash('image'),input_sha256:input.sha256,request_sha256:request.sha256,response_sha256:response.sha256,runtime_sha256:runtime,policy_id:version.policy_id});
    return {input,request,response,gate,ledger};
  }
  const pair=(id,a,b,task=false)=>{const input=save(id+'.input',{unit_fixture:true,id,...(scope?{intervention_scope:scope}:{})});return {case_id:id,task_id:'heldout-'+id,...(task?{}:{kind:id}),baseline:arm(id,'a',input,parent,a,task),candidate:arm(id,'b',input,candidate,b,task)};};
  return {schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:candidate.parent,runtime_sha256:runtime,evidence_root:root,cost_ratio_limit:1,local_cases:[pair('normal',1,1),pair('failure',0,1)],task_cases:[pair('task',1,1,true)]};
}

test('policy-only proposal changes version, retains raw source, and stays inactive until evaluated',t=>{
  const {dir,store}=setup(t),initial=store.read().active,p=proposal(dir,store),v=store.propose(p);
  assert.equal(v.experiences.length,0);assert.notEqual(v.policy_id,configId([]));assert.deepEqual(v.execution_policy,policy());
  assert.equal(store.read().active,initial);assert.equal(v.quarantined,false);assert.deepEqual(runtimeConfig(v,'enforce').execution_policy,policy());
  assert.equal(store.propose(p).duplicate,true);assert.equal(store.read().proposals[v.proposal_id].proposal.policy_sources.length,1);
  const r=report(dir,store,v);
  assert.match(store.evaluate({...r,task_cases:[]}).reasons.join('; '),/task-level/);
  assert.match(store.evaluate({...r,provenance:'synthetic'}).reasons.join('; '),/real-model/);
  const evaluation=store.evaluate(r);assert.equal(evaluation.eligible,true);store.promote(evaluation.id);
  assert.equal(store.read().active,v.id);store.rollback(initial);assert.equal(store.read().active,initial);
});
test('policy changes are bound to raw response, supplied provenance and exact parent policy',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store),bad=structuredClone(p);bad.execution_policy.rules[0].effect.priority=9;
  assert.throws(()=>store.propose(bad),/differs from raw/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.policy_sources=[]})),/source citations/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.policy_sources[0].event_indices=[9]})),/not supplied/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>delete p.existing_execution_policy})),/exact source-task policy/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>p.existing_execution_policy=policy()})),/exact source-task policy/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>delete p.execution_policy})),/invalid candidate proposal/);
});

test('an otherwise complete old-scope report cannot publish an execution policy',t=>{
  const {dir,store}=setup(t),initial=store.read().active,v=store.propose(proposal(dir,store));
  const evaluation=store.evaluate(report(dir,store,v,{scope:null}));
  assert.equal(evaluation.eligible,false);assert.match(evaluation.reasons.join('; '),/intervention scope/);
  assert.throws(()=>store.promote(evaluation.id),/intervention scope/);assert.equal(store.read().active,initial);
});
test('new tasks inherit policy, replacement removes rules, unchanged proposals retain identity, stale tasks rejected',t=>{
  const {dir,store}=setup(t),v=store.propose(proposal(dir,store));store.promote(store.evaluate(report(dir,store,v)).id);
  const unchanged=store.propose(proposal(dir,store,{task:'same-policy'}));assert.equal(unchanged.id,v.id);assert.equal(unchanged.unchanged,true);
  assert.equal(store.read().active,v.id);
  const retained=store.propose(proposal(dir,store,{task:'keep-policy',update:false}));assert.equal(retained.id,v.id);assert.deepEqual(retained.execution_policy,v.execution_policy);
  const stale=proposal(dir,store,{task:'old-task'});
  const cleared=store.propose(proposal(dir,store,{task:'clear-policy',value:{schema_version:1,rules:[]}}));
  assert.deepEqual(cleared.execution_policy.rules,[]);assert.notEqual(cleared.policy_id,v.policy_id);store.promote(store.evaluate(report(dir,store,cleared)).id);
  assert.throws(()=>store.propose(stale),/stale task experience version/);
});
test('invalid executable fields, null policies and unsupported action operations are rejected',t=>{
  const {dir,store}=setup(t);
  assert.throws(()=>store.propose(proposal(dir,store,{value:null})),/policy object/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.execution_policy.rules[0].effect.execute='pyautogui.click(1,2)'})));
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.execution_policy.rules[0].effect.priority=100})));
});
