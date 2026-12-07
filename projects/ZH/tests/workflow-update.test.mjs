// Workflow update admission uses schema, source and version contracts. All
// source/analysis data below is synthetic and cannot authorize publication.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {enforceWorkflowUpdate} from '../lib/workflow-update.mjs';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';
import {validateWorkflow} from '../yz_source/src/workflow-evolution.mjs';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {runtimeConfig,prepareConfig} from '../cli.mjs';

test('main graph learning can emit a full graph within native cap; ordinary learning stays bounded',()=>{
  const options={registry:path.resolve('.test-tmp','learning-limit'),mode:'enforce',learn:true,runtime_sha256:'a'.repeat(64)};
  const profile={structured_context:true,adaptive_recovery:true,max_output_tokens:32768};
  assert.equal(prepareConfig(profile,{workflow:BASE_MAIN_WORKFLOW},options).collaboration_learning.max_output_tokens,32768);
  assert.equal(prepareConfig(profile,{},options).collaboration_learning.max_output_tokens,4096);
  assert.equal(prepareConfig({...profile,max_output_tokens:2048},{workflow:BASE_MAIN_WORKFLOW},options).collaboration_learning.max_output_tokens,2048);
});

const hash=x=>createHash('sha256').update(x).digest('hex');
const base=()=>validateWorkflow(structuredClone(BASE_MAIN_WORKFLOW));
function setup(t,main=true) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'main-update-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
  const store=new ExperienceStore(path.join(dir,'store'));store.init(hash('update-test-runtime'),{mainWorkflow:main});return {store,dir};
}
function broadUpdate() {
  const graph=base(),links=['next','on_true','on_false','on_success','on_failure','on_action','on_done','on_fail','on_error'];
  for(const node of graph.nodes) {
    node.id='new_'+node.id;for(const key of links)if(node[key])node[key]='new_'+node[key];
  }
  graph.entry='new_'+graph.entry;graph.max_model_requests=64;
  for(const node of graph.nodes.filter(n=>n.type==='branch').slice(0,3)) {
    node.condition={kind:'always'};[node.on_true,node.on_false]=[node.on_false,node.on_true];
  }
  graph.nodes.find(n=>n.id==='new_finish_failure').mode='success';
  return validateWorkflow(graph);
}
function proposeInput(store,dir,workflow) {
  const state=store.read(),active=state.versions[state.active];
  const source={taskId:'offline-update-task',halted:'limit',collaborationEvolution:runtimeConfig(active,'enforce'),evidence:{},events:[
    {type:'role_applied',role:'converter',step:0},{type:'main_workflow_branch',step:0,matched:true},{type:'halt',reason:'limit',step:1}]};
  const meta=store.ingest(JSON.stringify(source),'synthetic');
  const response={experiences:[],retire_ids:[],reason:'Synthetic full workflow update fixture',workflow,workflow_sources:[{
    task_id:source.taskId,snapshot_sha256:meta.snapshot_sha256,evidence_ids:[],event_indices:[0,1],outcome:'unknown'}]};
  const data={source_sha256:meta.snapshot_sha256,task:{taskId:source.taskId},existing_experiences:[],
    existing_workflow:active.workflow??null,events:source.events.map((value,index)=>({value,index})),evidence:[]};
  const request=JSON.stringify({messages:[{role:'user',content:JSON.stringify(data)}]}),raw=JSON.stringify(response);
  const request_path=path.join(dir,'request-'+hash(raw)+'.json'),response_path=path.join(dir,'response-'+hash(raw)+'.json');
  fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
  return {...response,source_sha256:meta.snapshot_sha256,analysis:{provenance:'synthetic',request_sha256:hash(request),
    response_sha256:hash(raw),request_path,response_path}};
}

test('main initialization remains explicit and does not migrate an existing legacy registry',t=>{
  const {store}=setup(t),s=store.read(),v=s.versions[s.active];
  assert.deepEqual(v.workflow,base());assert.equal(v.generation,0);assert.equal(v.parent,null);
  const legacy=setup(t,false).store;assert.equal(legacy.read().versions[legacy.read().active].workflow,undefined);
  assert.throws(()=>legacy.init(hash('update-test-runtime'),{mainWorkflow:true}),/cannot migrate/);
});
test('complete main graph rewrite may change entry, IDs, conditions, edges and lifecycle content',()=>{
  const changed=broadUpdate();assert.deepEqual(enforceWorkflowUpdate(base(),changed),changed);
  assert.notEqual(changed.entry,base().entry);assert.equal(changed.max_model_requests,64);
});
test('valid relative budget changes have no step-size restriction',()=>{
  const changed=base();changed.max_steps=48;changed.max_role_calls=8;changed.max_solver_calls=2;changed.max_model_requests=64;
  assert.deepEqual(enforceWorkflowUpdate(base(),changed),changed);
});
test('absolute execution caps and native graph correctness remain enforced',()=>{
  for(const key of ['max_steps','max_role_calls','max_solver_calls','max_model_requests']) {
    const bad=base();bad[key]={max_steps:97,max_role_calls:17,max_solver_calls:5,max_model_requests:65}[key];
    assert.throws(()=>enforceWorkflowUpdate(base(),bad),new RegExp('invalid '+key));
  }
  const dangling=base();dangling.nodes.find(n=>n.type==='branch').on_true='missing';
  assert.throws(()=>enforceWorkflowUpdate(base(),dangling),/dangling/);
});
test('enabled main workflow cannot be removed or migrated through learned updates',()=>{
  assert.throws(()=>enforceWorkflowUpdate(base(),null),/explicit baseline bootstrap/);
  assert.throws(()=>enforceWorkflowUpdate(null,base()),/explicit baseline bootstrap/);
  const legacy={schema_version:1,hook:'before_solver',entry:'end',max_steps:1,max_role_calls:0,nodes:[{id:'end',type:'end'}]};
  assert.throws(()=>enforceWorkflowUpdate(legacy,base()),/hook migration/);
  assert.throws(()=>enforceWorkflowUpdate(base(),legacy),/hook migration/);
  assert.deepEqual(enforceWorkflowUpdate(null,legacy),validateWorkflow(legacy));
  assert.equal(enforceWorkflowUpdate(legacy,null),null);
});
test('large source-bound update becomes an inactive quarantined candidate without a clip report',t=>{
  const {store,dir}=setup(t),initial=store.read().active,changed=broadUpdate();
  const candidate=store.propose(proposeInput(store,dir,changed));
  assert.deepEqual(candidate.workflow,changed);assert.equal(candidate.quarantined,true);assert.equal(store.read().active,initial);
  assert.equal(Object.hasOwn(candidate,'workflow_clip'),false);assert.equal(candidate.parent,initial);
  assert.deepEqual(store.read().versions[candidate.id].workflow,changed);
  assert.ok(candidate.training_tasks.includes('offline-update-task'));
});
test('over-limit graph is rejected before candidate or analysis files are saved',t=>{
  const {store,dir}=setup(t),changed=base();changed.max_model_requests=65;
  const input=proposeInput(store,dir,changed);
  assert.throws(()=>store.propose(input),/invalid max_model_requests/);
  assert.equal(Object.keys(store.read().versions).length,1);assert.equal(fs.existsSync(path.join(store.directory,'analyses')),false);
});
test('workflow learning still requires the exact source-task parent graph',t=>{
  const {store,dir}=setup(t),input=proposeInput(store,dir,broadUpdate());
  const request=JSON.parse(fs.readFileSync(input.analysis.request_path)),data=JSON.parse(request.messages[0].content);
  data.existing_workflow.max_steps--;request.messages[0].content=JSON.stringify(data);
  const bytes=JSON.stringify(request);fs.writeFileSync(input.analysis.request_path,bytes);input.analysis.request_sha256=hash(bytes);
  assert.throws(()=>store.propose(input),/exact source-task workflow/);
});
test('graph candidates still require accepted coordination source citations',t=>{
  const {store,dir}=setup(t),input=proposeInput(store,dir,broadUpdate());
  input.workflow_sources[0].event_indices=[0];
  const response=JSON.parse(fs.readFileSync(input.analysis.response_path));response.workflow_sources=input.workflow_sources;
  const bytes=JSON.stringify(response);fs.writeFileSync(input.analysis.response_path,bytes);input.analysis.response_sha256=hash(bytes);
  assert.throws(()=>store.propose(input),/coordination evidence/);
});
