// Offline contract fixtures only: no network, real model or GUI.
// Imported 'real_model' attestations below exercise validation in disposable stores.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {runtimeConfig} from '../cli.mjs';
import {configId,experienceId,validateExperience,retrieveExperiences,validateCollaborationConfig} from '../yz_source/src/collaboration-experience.mjs';
import {validateWorkflow} from '../yz_source/src/workflow-evolution.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex'),runtime=hash('offline-workflow-store');
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
function graph() {return validateWorkflow({schema_version:1,hook:'before_solver',entry:'check',max_steps:8,max_role_calls:1,nodes:[
  {id:'check',type:'branch',condition:{kind:'role_failed',role:'planner'},on_true:'fetch',on_false:'end'},
  {id:'fetch',type:'retrieve_evidence',source:'missing_role_evidence',role:'planner',max_items:4,next:'retry'},
  {id:'retry',type:'role',role:'planner',on_success:'end',on_failure:'end'},
  {id:'end',type:'end'}]});}
function record(kind) {
  const value={...(kind===undefined?{}:{kind}),condition:'A dialog prerequisite is unknown',avoid_when:'The current observation confirms the prerequisite',
    lesson:'Check the prerequisite before repeating a rejected route',roles:{planner:'Identify the prerequisite',solver:'Inspect the current dialog',monitor:'Report the observed condition'},signals:['dialog','prerequisite']};
  return {...value,id:experienceId(value)};
}
function setup(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'cm-workflow-store-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));const store=new ExperienceStore(path.join(dir,'store'));store.init(runtime);return {dir,store};
}
function proposal(dir,store,{task='offline-train',workflow=graph(),update=true,records=[],synthetic=false,mutation=()=>{},inputMutation=()=>{}}={}) {
  const active=store.read().versions[store.read().active];
  const source={taskId:task,halted:'limit',collaborationEvolution:runtimeConfig(active,'enforce'),events:[
    {type:'role_applied',role:'converter',step:0},{type:'role_unavailable',role:'planner',reason:'missing archived evidence',step:0},
    {type:'halt',reason:'limit',step:1}],evidence:{}};
  const meta=store.ingest(JSON.stringify(source),synthetic?'synthetic':'production_snapshot');
  const citation={task_id:task,snapshot_sha256:meta.snapshot_sha256,event_indices:[0,1],evidence_ids:[],outcome:'unknown'};
  const response={experiences:records.map(row=>({...row,sources:[citation]})),retire_ids:[],reason:'Offline coordination fixture shows archived evidence unavailable to the Planner',
    ...(update?{workflow,workflow_sources:[citation]}:{})};mutation(response);
  const input={source_sha256:meta.snapshot_sha256,task:{taskId:task},existing_experiences:active.experiences,
    existing_execution_policy:active.execution_policy??null,existing_workflow:active.workflow??null,
    events:source.events.map((value,index)=>({value,index})),evidence:[]};inputMutation(input);
  const request=JSON.stringify({messages:[{role:'user',content:JSON.stringify(input)}]}),raw=JSON.stringify(response);
  const request_path=path.join(dir,hash(request)+'.request.json'),response_path=path.join(dir,hash(raw)+'.response.txt');
  fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
  return {source_sha256:meta.snapshot_sha256,...response,analysis:{provenance:synthetic?'synthetic':'real_model',request_sha256:hash(request),response_sha256:hash(raw),request_path,response_path}};
}
// Full artifact contracts are exercised using labelled offline fixtures. These
// disposable reports never enter a production registry or claim measured quality.
function report(dir,store,candidate,{scope='workflow',changed=true}={}) {
  const root=path.join(dir,'report-'+candidate.id+'-'+Math.random().toString(16).slice(2));fs.mkdirSync(root);
  const parent=store.read().versions[candidate.parent];
  const save=(name,value)=>{const bytes=JSON.stringify(value);fs.writeFileSync(path.join(root,name),bytes);return {path:name,sha256:hash(bytes)};};
  function arm(id,tag,input,version,score,task) {
    const request=save(id+tag+'.request',{offline_fixture:true,version:version.policy_id});
    const response=save(id+tag+'.response',{offline_fixture:true,score});
    const gate=save(id+tag+'.gate',{producer:task?'production_task_gate':'production_gate',input_sha256:input.sha256,
      response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score,
      ...(!task?{workflow:{producer:'native_workflow_execution',boundary:'before_solver',stopped_before_gui:true,completed:true,
        operations:changed&&tag==='b'?[{role:'planner'}]:[]}}:{})});
    const ledger=save(id+tag+'.ledger',{provenance:'real_model',settled:true,calls:1,cost:1,model:'offline-unit-fixture',
      config_sha256:hash('config'),screenshot_sha256:hash('image'),input_sha256:input.sha256,request_sha256:request.sha256,response_sha256:response.sha256,runtime_sha256:runtime,policy_id:version.policy_id});
    return {input,request,response,gate,ledger};
  }
  const pair=(id,a,b,task=false)=>{const input=save(id+'.input',{offline_fixture:true,id,...(scope?{intervention_scope:scope}:{})});return {case_id:id,task_id:'heldout-'+id,...(task?{}:{kind:id}),baseline:arm(id,'a',input,parent,a,task),candidate:arm(id,'b',input,candidate,b,task)};};
  return {schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:candidate.parent,runtime_sha256:runtime,evidence_root:root,cost_ratio_limit:1,
    local_cases:[pair('normal',1,1),pair('failure',0,1)],task_cases:[pair('task',1,1,true)]};
}

test('explicit task lessons reach runtime retrieval, collaboration lessons remain available only to learning',()=>{
  const task=record('task'),collaboration=record('collaboration'),legacy=record();
  const found=retrieveExperiences({experiences:[collaboration,task,legacy]},'dialog prerequisite',3);
  assert.deepEqual(new Set(found.map(row=>row.id)),new Set([task.id,legacy.id]));
  assert.deepEqual(retrieveExperiences({experiences:[collaboration]},'dialog prerequisite',3),[]);
  assert.notEqual(task.id,collaboration.id);assert.notEqual(task.id,legacy.id);
  assert.throws(()=>experienceId({...task,kind:'workflow'}),/unknown experience kind/);
});
test('legacy hashes and null workflow retain old config identity',()=>{
  const legacy=record();const {id,...content}=legacy;
  assert.equal(id,hash(JSON.stringify(stable(content))));assert.equal(configId([legacy]),hash(JSON.stringify(stable([legacy]))));
  assert.equal(configId([legacy],null,null),configId([legacy]));assert.deepEqual(validateExperience(legacy),legacy);
  const cfg={schema_version:1,mode:'enforce',version_id:configId([legacy]),experiences:[legacy],workflow:null};
  assert.equal(validateCollaborationConfig(cfg).workflow,undefined);
});
test('workflow-only candidate is versioned, source-bound, inactive and exported by runtime config',t=>{
  const {dir,store}=setup(t),initial=store.read().active,p=proposal(dir,store),v=store.propose(p);
  assert.equal(v.experiences.length,0);assert.notEqual(v.policy_id,configId([]));assert.deepEqual(v.workflow,graph());
  assert.deepEqual(runtimeConfig(v,'enforce').workflow,graph());assert.equal(store.read().active,initial);
  assert.equal(store.propose(p).duplicate,true);assert.equal(store.read().proposals[v.proposal_id].proposal.workflow_sources.length,1);
  assert.throws(()=>store.promote(hash('missing report')),/unknown evaluation report/);
  const changed=runtimeConfig(v);changed.workflow.max_steps++;
  assert.throws(()=>validateCollaborationConfig(changed),/version hash mismatch/);
});
test('workflow proposals bind raw output, current graph, shown events and stored experience classes',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store),bad=structuredClone(p);bad.workflow.max_steps++;
  assert.throws(()=>store.propose(bad),/differs from raw/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.workflow_sources=[]})),/source citations/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.workflow_sources[0].event_indices=[99]})),/not supplied/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>p.workflow_sources[0].event_indices=[0]})),/coordination evidence/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>delete p.existing_workflow})),/exact source-task workflow/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>p.existing_workflow=graph()})),/exact source-task workflow/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>p.events[1].value.reason='invented coordination failure'})),/trace differs/);
  assert.throws(()=>store.propose(proposal(dir,store,{inputMutation:p=>p.existing_experiences=[record('collaboration')]})),/experiences differ/);
  assert.throws(()=>store.propose(proposal(dir,store,{mutation:p=>delete p.workflow})),/invalid candidate proposal/);
});
test('synthetic workflow plus both experience kinds remain quarantined and cannot publish',t=>{
  const {dir,store}=setup(t),initial=store.read().active;
  const v=store.propose(proposal(dir,store,{synthetic:true,records:[record('task'),record('collaboration')]}));
  assert.equal(v.quarantined,true);assert.deepEqual(v.experiences.map(row=>row.kind).sort(),['collaboration','task']);
  const evaluation=store.evaluate(report(dir,store,v));assert.equal(evaluation.eligible,false);assert.match(evaluation.reasons.join(' '),/quarantined/);
  assert.throws(()=>store.promote(evaluation.id),/quarantined/);assert.equal(store.read().active,initial);
});
test('workflow survives inheritance across versions, clears explicitly, and rejects stale task proposals',t=>{
  const {dir,store}=setup(t),v=store.propose(proposal(dir,store));
  const first=store.evaluate(report(dir,store,v));assert.equal(first.eligible,true,JSON.stringify(first));store.promote(first.id);
  const retained=store.propose(proposal(dir,store,{task:'typed-memory',update:false,records:[record('task'),record('collaboration')]}));
  assert.deepEqual(retained.workflow,v.workflow);assert.equal(retained.generation,2);
  const second=store.evaluate(report(dir,store,retained));assert.equal(second.eligible,true,JSON.stringify(second));store.promote(second.id);
  const same=store.propose(proposal(dir,store,{task:'unchanged',update:false}));assert.equal(same.unchanged,true);
  const stale=proposal(dir,store,{task:'old-task'});
  const cleared=store.propose(proposal(dir,store,{task:'clear-graph',workflow:null}));
  assert.equal(cleared.workflow,undefined);assert.equal(runtimeConfig(cleared).workflow,undefined);assert.equal(cleared.generation,3);
  const third=store.evaluate(report(dir,store,cleared));assert.equal(third.eligible,true,JSON.stringify(third));store.promote(third.id);
  assert.throws(()=>store.propose(stale),/stale task experience version/);
});
test('changed workflow requires heldout scope, task gates and an executed local operation difference',t=>{
  const {dir,store}=setup(t),v=store.propose(proposal(dir,store));
  for(const r of [report(dir,store,v,{scope:null}),report(dir,store,v,{changed:false}),{...report(dir,store,v),task_cases:[]}]) {
    const verdict=store.evaluate(r);assert.equal(verdict.eligible,false);assert.throws(()=>store.promote(verdict.id));
  }
});

test('unpublished collaboration notes accumulate for the next learner without changing task configuration',t=>{
  const {dir,store}=setup(t),initial=store.read().active;
  const first=store.propose(proposal(dir,store,{task:'collaboration-source-task',update:false,records:[record('collaboration'),record('task')]}));
  const context=store.learningContext();assert.equal(store.read().active,initial);assert.equal(context.hypotheses.length,1);
  const note=context.hypotheses[0];assert.equal(note.status,'unvalidated_hypothesis');assert.equal(note.experience.kind,'collaboration');
  assert.equal(note.candidate_version_id,first.id);assert.equal(note.experience.sources[0].task_id,'collaboration-source-task');
  assert.deepEqual(runtimeConfig(store.read().versions[initial]).experiences,[]);
  const next=store.propose(proposal(dir,store,{task:'next-task',inputMutation:p=>p.learning_context=context}));
  assert.deepEqual(next.workflow,graph());assert.equal(store.read().active,initial);
  assert.ok(next.training_tasks.includes('collaboration-source-task'));assert.ok(next.training_tasks.includes('next-task'));
  assert.ok(first.training_snapshots.every(id=>next.training_snapshots.includes(id)));
  const leaked=report(dir,store,next);leaked.task_cases[0].task_id='collaboration-source-task';
  assert.match(store.evaluate(leaked).reasons.join(' '),/leaked/);
});
test('learning-only hypotheses exclude synthetic notes and reject altered records, attribution or artifacts',t=>{
  const {dir,store}=setup(t);
  store.propose(proposal(dir,store,{task:'synthetic-note',synthetic:true,update:false,records:[record('collaboration')]}));
  assert.deepEqual(store.learningContext().hypotheses,[]);
  const actual=store.propose(proposal(dir,store,{task:'attested-note',update:false,records:[record('collaboration')]}));
  const context=store.learningContext();assert.equal(context.hypotheses.length,1);
  const wrong=structuredClone(context);wrong.hypotheses[0].experience.lesson='Invented new coordination lesson';
  assert.throws(()=>store.propose(proposal(dir,store,{task:'tampered-note',inputMutation:p=>p.learning_context=wrong})),/differs from registry source/);
  const attribution=structuredClone(context);attribution.hypotheses[0].candidate_version_id=hash('wrong version');
  assert.throws(()=>store.propose(proposal(dir,store,{task:'tampered-version',inputMutation:p=>p.learning_context=attribution})),/differs from registry source/);
  const derived=store.propose(proposal(dir,store,{task:'derived-graph',inputMutation:p=>p.learning_context=context}));
  const state=store.read(),archive=state.proposals[actual.proposal_id].proposal.analysis.response_path;
  fs.appendFileSync(path.join(store.directory,archive),'changed');
  assert.throws(()=>store.learningContext(),/artifact hash mismatch/);
  const assessment=store.evaluate(report(dir,store,derived));assert.equal(assessment.eligible,false);
  assert.match(assessment.reasons.join(' '),/hypothesis analysis artifact hash mismatch/);
  assert.throws(()=>store.promote(assessment.id),/artifact hash mismatch/);
});
test('learning context retains more than eight source-bound collaboration observations',t=>{
  const {dir,store}=setup(t);
  for(let index=0;index<10;index++) {
    const row=record('collaboration');row.lesson+=' Variant '+index;row.id=experienceId(row);
    store.propose(proposal(dir,store,{task:'pool-'+index,update:false,records:[row]}));
  }
  const context=store.learningContext();assert.equal(context.hypotheses.length,10);
  assert.equal(new Set(context.hypotheses.map(row=>row.experience.id)).size,10);
  assert.equal(context.hypotheses[0].experience.sources[0].task_id,'pool-9');
});

test('same collaboration lesson keeps corroboration from later batches and unchanged proposals',t=>{
  const {dir,store}=setup(t),r=record('collaboration');
  const first=store.propose(proposal(dir,store,{task:'first-observation',records:[r]}));
  const evaluated=store.evaluate(report(dir,store,first));assert.equal(evaluated.eligible,true);store.promote(evaluated.id);
  const second=store.propose(proposal(dir,store,{task:'second-observation',records:[r],update:false}));
  assert.equal(second.unchanged,true);
  const context=store.learningContext();assert.equal(context.hypotheses.length,2);
  assert.deepEqual(new Set(context.hypotheses.map(h=>h.experience.sources[0].task_id)),new Set(['first-observation','second-observation']));
  assert.equal(new Set(context.hypotheses.map(h=>h.experience.id)).size,1);
  const synthetic=store.propose(proposal(dir,store,{task:'synthetic-unchanged',records:[r],update:false,synthetic:true}));
  assert.equal(synthetic.unchanged,true);assert.equal(synthetic.proposal_quarantined,true);
  const unattested=proposal(dir,store,{task:'unattested-unchanged',records:[r],update:false});
  delete unattested.analysis.request_path;delete unattested.analysis.response_path;
  const unverified=store.propose(unattested);assert.equal(unverified.unchanged,true);assert.equal(unverified.proposal_quarantined,true);
  assert.equal(store.learningContext().hypotheses.length,2);
  const followup=store.propose(proposal(dir,store,{task:'followup',inputMutation:p=>p.learning_context=context}));
  assert.equal(followup.unchanged,true);
});

function historicalInput(dir,store,note) {
  const state=store.read(),p=state.proposals[note.proposal_id].proposal;
  const request=JSON.parse(fs.readFileSync(path.join(store.directory,p.analysis.request_path),'utf8'));
  return JSON.parse(request.messages.find(row=>row.role==='user').content);
}

test('workflow can cite rehydrated collaboration evidence across earlier active graph versions',t=>{
  const {dir,store}=setup(t);
  const first=store.propose(proposal(dir,store,{task:'historical-coordination',records:[record('collaboration')]}));
  const evaluation=store.evaluate(report(dir,store,first));assert.equal(evaluation.eligible,true);store.promote(evaluation.id);
  const context=store.learningContext(),old=historicalInput(dir,store,context.hypotheses[0]);
  assert.notDeepEqual(old.existing_workflow,graph());
  const changed=graph();changed.max_steps=9;
  const next=store.propose(proposal(dir,store,{task:'current-training',workflow:changed,
    mutation:p=>p.workflow_sources=context.hypotheses[0].experience.sources,
    inputMutation:p=>{p.learning_context=context;p.historical_trajectories=[old];}}));
  assert.equal(next.workflow.max_steps,9);assert.equal(next.quarantined,false);
  assert.ok(next.training_tasks.includes('historical-coordination'));
  const leaked=report(dir,store,next);leaked.task_cases[0].task_id='historical-coordination';
  assert.match(store.evaluate(leaked).reasons.join(' '),/leaked/);
});

test('historical citations require shown intact original evidence and an attested context source',t=>{
  const {dir,store}=setup(t);
  store.propose(proposal(dir,store,{task:'original-collaboration',records:[record('collaboration')],update:false}));
  const context=store.learningContext(),old=historicalInput(dir,store,context.hypotheses[0]);
  const attempt=(task,alter)=>proposal(dir,store,{task,
    mutation:p=>p.workflow_sources=context.hypotheses[0].experience.sources,
    inputMutation:p=>{p.learning_context=structuredClone(context);p.historical_trajectories=[structuredClone(old)];alter(p);}});
  assert.throws(()=>store.propose(attempt('not-shown',p=>delete p.historical_trajectories)),/not supplied/);
  assert.throws(()=>store.propose(attempt('edited-history',p=>p.historical_trajectories[0].events[1].value.reason='invented')),/trace differs/);
  assert.throws(()=>store.propose(attempt('detached-history',p=>p.learning_context.hypotheses=[])),/lacks supplied collaboration provenance/);
  assert.throws(()=>store.propose(attempt('duplicate-history',p=>p.historical_trajectories.push(structuredClone(old)))),/duplicate or nested historical/);
  assert.throws(()=>store.propose(attempt('edited-attribution',p=>p.learning_context.hypotheses[0].candidate_version_id=hash('forged'))),/differs from registry source/);
});
