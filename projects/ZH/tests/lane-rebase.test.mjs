// Disposable synthetic artifacts exercise native promotion contracts; no API or GUI.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {runtimeConfig} from '../cli.mjs';
import {experienceId} from '../yz_source/src/collaboration-experience.mjs';
import {normalizeResponseForRequest} from '../lib/workflow-proposal.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex'),runtime=hash('lane rebase offline fixture');
function setup(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'jz-lane-rebase-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const store=new ExperienceStore(path.join(dir,'store'));store.init(runtime);return {dir,store};
}
const graph={schema_version:1,hook:'before_solver',entry:'check',max_steps:8,max_role_calls:1,nodes:[
  {id:'check',type:'branch',condition:{kind:'role_failed',role:'planner'},on_true:'fetch',on_false:'end'},
  {id:'fetch',type:'retrieve_evidence',source:'missing_role_evidence',role:'planner',max_items:4,next:'retry'},
  {id:'retry',type:'role',role:'planner',on_success:'end',on_failure:'end'},
  {id:'end',type:'end'}]};
function propose(dir,store,lane,{suffix='',alter=()=>{}}={}) {
  const state=store.read(),parent=state.versions[state.active],task='offline-'+lane+suffix;
  const snapshot={taskId:task,halted:'done',collaborationEvolution:runtimeConfig(parent,'enforce'),
    events:[{type:'role_applied',role:'converter',step:0},{type:'role_unavailable',role:'planner',step:0},
      {type:'halt',reason:'done',step:1}],evidence:{}};
  const source=store.ingest(JSON.stringify(snapshot),'production_snapshot');
  const citation={task_id:task,snapshot_sha256:source.snapshot_sha256,event_indices:[0,1],evidence_ids:[],outcome:'unknown'};
  const record={kind:lane==='task'?'task':'collaboration',condition:'A dialog prerequisite is uncertain'+suffix,
    avoid_when:'The current observation confirms the prerequisite',lesson:'Inspect the prerequisite before repeating a route',
    roles:{planner:'Explain the missing prerequisite',solver:'Inspect the dialog',monitor:'Report observed progress'},signals:['dialog']};
  record.id=experienceId(record);
  const response={experiences:[{...record,sources:[citation]}],retire_ids:[],reason:'Offline isolated lane example',
    ...(lane==='workflow'?{workflow:graph,workflow_sources:[citation]}:{})};
  const input={source_sha256:source.snapshot_sha256,task:{taskId:task},existing_experiences:parent.experiences,
    existing_workflow:parent.workflow??null,existing_execution_policy:parent.execution_policy??null,
    events:snapshot.events.map((value,index)=>({index,value})),evidence:[],
    learning_lane:{name:lane,independent_model_call:true,other_lane_output_supplied:false}};
  alter(response,input);
  const request=JSON.stringify({messages:[{role:'user',content:JSON.stringify(input)}]}),raw=JSON.stringify(response);
  const request_path=path.join(dir,hash(request)+'.request.json'),response_path=path.join(dir,hash(raw)+'.response.txt');
  fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
  const proposal={...response,source_sha256:source.snapshot_sha256,analysis:{provenance:'real_model',
    request_sha256:hash(request),response_sha256:hash(raw),request_path,response_path}};
  return {candidate:store.propose(proposal),proposal};
}
function report(dir,store,candidate) {
  const root=path.join(dir,'evidence-'+candidate.id);fs.mkdirSync(root);
  const parent=store.read().versions[candidate.parent];
  const save=(name,value)=>{const bytes=JSON.stringify(value);fs.writeFileSync(path.join(root,name),bytes);return {path:name,sha256:hash(bytes)};};
  function arm(id,side,input,version,score,task) {
    const request=save(id+side+'.request',{offline_fixture:true,version:version.policy_id}),response=save(id+side+'.response',{offline_fixture:true,score});
    const gate=save(id+side+'.gate',{producer:task?'production_task_gate':'production_gate',input_sha256:input.sha256,
      response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score,
      ...(!task?{workflow:{producer:'native_workflow_execution',boundary:'before_solver',stopped_before_gui:true,
        completed:true,operations:side==='b'?[{role:'planner'}]:[]}}:{})});
    const ledger=save(id+side+'.ledger',{provenance:'real_model',settled:true,calls:1,cost:1,model:'offline-unit-fixture',
      config_sha256:hash('config'),screenshot_sha256:hash('image'),input_sha256:input.sha256,
      request_sha256:request.sha256,response_sha256:response.sha256,runtime_sha256:runtime,policy_id:version.policy_id});
    return {input,request,response,gate,ledger};
  }
  const pair=(id,a,b,task=false)=>{const input=save(id+'.input',{offline_fixture:true,id,intervention_scope:'workflow'});
    return {case_id:id,task_id:'heldout-'+id,...(task?{}:{kind:id}),baseline:arm(id,'a',input,parent,a,task),candidate:arm(id,'b',input,candidate,b,task)};};
  return {schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:candidate.parent,runtime_sha256:runtime,
    evidence_root:root,cost_ratio_limit:1,local_cases:[pair('normal',1,1),pair('failure',0,1)],task_cases:[pair('task',1,1,true)]};
}
function promote(dir,store,candidate) {
  const verdict=store.evaluate(report(dir,store,candidate));assert.equal(verdict.eligible,true,verdict.reasons.join('; '));
  return {verdict,version:store.promote(verdict.id)};
}

for(const first of ['task','workflow'])test(`publishing ${first} preserves the sibling through proven rebase and fresh validation`,t=>{
  const {dir,store}=setup(t),task=propose(dir,store,'task').candidate,workflow=propose(dir,store,'workflow').candidate;
  const candidates={task,workflow},second=first==='task'?'workflow':'task';
  const originalStore=store.read(),originalProposal=structuredClone(originalStore.proposals[candidates[second].proposal_id]);
  const proof=promote(dir,store,candidates[first]);
  const rebased=store.rebase(candidates[second].id,second);
  assert.equal(rebased.parent,candidates[first].id);assert.notEqual(rebased.id,candidates[second].id);
  assert.deepEqual(rebased.workflow,workflow.workflow);
  assert.deepEqual(new Set(rebased.experiences.map(x=>x.kind)),new Set(['task','collaboration']));
  assert.deepEqual(store.read().proposals[candidates[second].proposal_id],originalProposal);
  assert.deepEqual(rebased.derivation,{kind:'lane_rebase',candidate_id:candidates[second].id,parent_id:candidates[second].parent,lane:second});
  assert.equal(store.read().active,candidates[first].id);assert.equal(Object.keys(store.read().reports).length,1);
  assert.throws(()=>store.promote(proof.verdict.id),/stale|incompatible/);
  assert.equal(store.rebase(candidates[second].id,second).id,rebased.id);
  promote(dir,store,rebased);assert.equal(store.read().active,rebased.id);
  for(const id of [...task.training_tasks,...workflow.training_tasks])assert.ok(rebased.training_tasks.includes(id));
});

test('same-lane publication requires fresh learning and cannot be overwritten',t=>{
  const {dir,store}=setup(t),a=propose(dir,store,'task').candidate,b=propose(dir,store,'task',{suffix:'-other'}).candidate;
  promote(dir,store,a);const before=fs.readFileSync(store.filename,'utf8');
  assert.throws(()=>store.rebase(b.id,'task'),/lane rebase conflict/);assert.equal(fs.readFileSync(store.filename,'utf8'),before);
});
test('tampering original analysis or source blocks rebase without changing active',t=>{
  for(const kind of ['analysis','source']) {
    const {dir,store}=setup(t),a=propose(dir,store,'task').candidate,b=propose(dir,store,'workflow').candidate;
    promote(dir,store,a);const state=store.read(),p=state.proposals[b.proposal_id].proposal;
    const file=kind==='analysis'?path.join(store.directory,p.analysis.response_path):path.join(store.directory,state.sources[p.source_sha256].path);
    fs.appendFileSync(file,' ');assert.throws(()=>store.rebase(b.id,'workflow'),/hash mismatch/);assert.equal(store.read().active,a.id);
  }
});
test('native source attestation enforces independent lane outputs',t=>{
  const {dir,store}=setup(t);
  assert.throws(()=>propose(dir,store,'task',{alter:r=>{r.workflow=graph;r.workflow_sources=r.experiences[0].sources;}}),/task lane response/);
  assert.throws(()=>propose(dir,store,'workflow',{alter:r=>{r.experiences[0].kind='task';delete r.experiences[0].id;}}),/another learning lane/);
  const input={existing_workflow:null,learning_lane:{name:'task'}};
  assert.throws(()=>normalizeResponseForRequest({workflow_decision:{action:'no_change',reason:'fixture'}},
    Buffer.from(JSON.stringify({messages:[{role:'user',content:JSON.stringify(input)}]}))),/task lane response/);
});
test('untagged historical proposal cannot masquerade as independent lane',t=>{
  const {dir,store}=setup(t),a=propose(dir,store,'task',{alter:(_r,i)=>{delete i.learning_lane;}}).candidate;
  assert.throws(()=>store.rebase(a.id,'task'),/explicitly independent/);
});
