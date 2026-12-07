// Fabricated unit fixtures; the 'real_model' labels below test import attestation
// checks in disposable stores. They do not represent paid or production validation.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {experienceId,configId} from '../yz_source/src/collaboration-experience.mjs';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex'),runtime=hash('unit runtime');
function setup(t) {
  const dir=fs.mkdtempSync(path.join(os.tmpdir(),'yz-collaboration-store-unit-'));
  t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));const store=new ExperienceStore(path.join(dir,'store'));store.init(runtime);return {dir,store};
}
function snapshot(task='train-a') {return {taskId:task,halted:'limit reached',events:[
  {type:'role_applied',role:'planner',step:0},{type:'action_dispatched',callId:'action',step:0},
  {type:'role_applied',role:'monitor',step:1},{type:'halt',reason:'limit reached',step:1}],
  evidence:{E1:{executed:true,complete:true,receipt_status:'success'}},
  feedback:[{role:'monitor',step:1,latest_action:{evidence_id:'E1',outcome:'ineffective'}}]};}
function record(extra={}) {const row={condition:'A dialog is open and route prerequisites are uncertain',avoid_when:'Current observation already verifies the prerequisite',
  lesson:'Make missing prerequisites explicit before repeating a failed route',roles:{planner:'State the prerequisite and what observation would refute it',
    solver:'Observe the prerequisite before repeating the route',monitor:'Report the observed prerequisite state to the planner'},signals:['dialog','prerequisite'],...extra};return {...row,id:experienceId(row)};}
function proposal(dir,store,{task='train-a',synthetic=false,recordOverride={},sourceOverride={},retire_ids=[],experiences=true}={}) {
  const active=store.read().versions[store.read().active];
  const source={...snapshot(task),collaborationEvolution:{schema_version:1,mode:'enforce',version_id:active.policy_id,experiences:active.experiences},...sourceOverride};
  const bytes=JSON.stringify(source);const meta=store.ingest(bytes,synthetic?'synthetic':'production_snapshot');
  const row={...record(recordOverride),sources:[{task_id:task,snapshot_sha256:meta.snapshot_sha256,evidence_ids:['E1'],event_indices:[2],outcome:'ineffective'}]};
  const response={experiences:experiences?[row]:[],retire_ids,reason:'Repeated route failed with an unverified prerequisite'};
  const request=JSON.stringify({unit_fixture:true,messages:[{role:'user',content:JSON.stringify({source_sha256:meta.snapshot_sha256,
    task:{taskId:task},events:source.events.map((value,index)=>({value,index})),evidence:Object.entries(source.evidence).map(([id,value])=>({id,value})),
    existing_experiences:source.collaborationEvolution?.experiences??[]})}]});const raw=JSON.stringify(response);
  const request_path=path.join(dir,hash(request)+'.request.json'),response_path=path.join(dir,hash(raw)+'.response.txt');
  fs.writeFileSync(request_path,request);fs.writeFileSync(response_path,raw);
  return {source_sha256:meta.snapshot_sha256,...response,analysis:{provenance:synthetic?'synthetic':'real_model',
    request_sha256:hash(request),response_sha256:hash(raw),request_path,response_path}};
}
function save(root,name,value) {const bytes=typeof value==='string'?value:JSON.stringify(value);fs.writeFileSync(path.join(root,name),bytes);return {path:name,sha256:hash(bytes)};}
function batchProposal(dir,store,{main=false}={}) {
  const active=store.read().versions[store.read().active];
  const items=['batch-a','batch-b'].map(task=>proposal(dir,store,{task,sourceOverride:main?{
    collaborationEvolution:{schema_version:1,mode:'enforce',version_id:active.policy_id,experiences:[],workflow:active.workflow},
    events:[...snapshot(task).events.slice(0,-1),{type:'main_workflow_step',step:1},snapshot(task).events.at(-1)]}: {}}));
  const inputs=items.map(p=>JSON.parse(JSON.parse(fs.readFileSync(p.analysis.request_path)).messages[0].content));
  if(main)for(const input of inputs)input.existing_workflow=active.workflow;
  inputs[0].batch_trajectories=[inputs[1]];
  const p=items[0];p.experiences[0].sources.push(items[1].experiences[0].sources[0]);
  if(main){p.workflow=active.workflow;p.workflow_sources=p.experiences[0].sources.map(c=>({...c,event_indices:[2,3]}));}
  function persist(){
    const req=JSON.stringify({unit_fixture:true,messages:[{role:'user',content:JSON.stringify(inputs[0])}]});
    const raw=JSON.stringify({experiences:p.experiences,retire_ids:p.retire_ids,reason:p.reason,...(main?{workflow:p.workflow,workflow_sources:p.workflow_sources}:{})});
    p.analysis.request_path=path.join(dir,hash(req)+'.request.json');fs.writeFileSync(p.analysis.request_path,req);p.analysis.request_sha256=hash(req);
    p.analysis.response_path=path.join(dir,hash(raw)+'.response.txt');fs.writeFileSync(p.analysis.response_path,raw);p.analysis.response_sha256=hash(raw);
    return p;
  }
  return {p:persist(),inputs,persist};
}
test('batch binds every source, excludes all training tasks and rejects tampered or duplicate trajectories',t=>{
  const {dir,store}=setup(t),b=batchProposal(dir,store),v=store.propose(b.p);
  assert.equal(v.quarantined,false);assert.deepEqual(v.training_tasks,['batch-a','batch-b']);
  const reportValue=report(dir,store,v);reportValue.task_cases[0].task_id='batch-b';
  assert.match(store.evaluate(reportValue).reasons.join(' '),/leaked/);
  b.inputs[1].events[0].value.role='critic';assert.throws(()=>store.propose(b.persist()),/trace differs/);
  b.inputs[1].events[0].value.role='planner';b.inputs[0].batch_trajectories.push(b.inputs[1]);
  assert.throws(()=>store.propose(b.persist()),/duplicate/);
});
test('batch graph accepts a grounded single-task hypothesis and still requires coordination provenance',t=>{
  const {dir}=setup(t),store=new ExperienceStore(path.join(dir,'main'));store.init(runtime,{mainWorkflow:true});
  const b=batchProposal(dir,store,{main:true});assert.equal(store.propose(b.p).quarantined,false);
  b.p.workflow_sources.pop();const candidate=store.propose(b.persist());assert.equal(candidate.quarantined,false);
  assert.notEqual(store.read().active,candidate.id);
  b.p.workflow_sources[0].event_indices=[2];assert.throws(()=>store.propose(b.persist()),/coordination evidence/);
});
function report(dir,store,candidate,name='evidence') {
  const root=path.join(dir,name);fs.mkdirSync(root);const parent=store.read().versions[candidate.parent];
  function side(id,tag,input,version,score,task=false) {
    const request=save(root,id+tag+'.request',{unit_fixture:true,version:version.policy_id});
    const response=save(root,id+tag+'.response',{unit_fixture:true,score});
    const gate=save(root,id+tag+'.gate',{producer:task?'production_task_gate':'production_gate',input_sha256:input.sha256,
      response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score});
    const ledger=save(root,id+tag+'.ledger',{provenance:'real_model',settled:true,calls:1,cost:1,model:'unit-only-fixture',
      config_sha256:hash('unit config'),screenshot_sha256:hash('unit image'),input_sha256:input.sha256,
      request_sha256:request.sha256,response_sha256:response.sha256,runtime_sha256:runtime,policy_id:version.policy_id});
    return {input,request,response,gate,ledger};
  }
  function pair(id,a,b,task=false) {const input=save(root,id+'.input',{unit_fixture:true,id});return {
    case_id:id,task_id:'heldout-'+id,...(task?{}:{kind:id}),baseline:side(id,'a',input,parent,a,task),candidate:side(id,'b',input,candidate,b,task)};}
  return {schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:candidate.parent,runtime_sha256:runtime,
    evidence_root:root,cost_ratio_limit:1,local_cases:[pair('normal',1,1),pair('failure',0,1)],task_cases:[pair('task',1,1,true)]};
}
function rewriteAnalysis(dir,input,change) {
  change(input);const raw=JSON.stringify({experiences:input.experiences,retire_ids:input.retire_ids,reason:input.reason});
  input.analysis.response_sha256=hash(raw);input.analysis.response_path=path.join(dir,hash(raw)+'.response.txt');fs.writeFileSync(input.analysis.response_path,raw);return input;
}

test('source pin, immutable copies, terminal requirement and provenance cannot be laundered',t=>{
  const {store}=setup(t);assert.throws(()=>store.init(hash('changed source')),/already pinned/);
  const bytes=JSON.stringify(snapshot()),meta=store.ingest(bytes,'synthetic');assert.equal(meta.duplicate,false);
  assert.equal(store.ingest(bytes,'synthetic').duplicate,true);
  assert.throws(()=>store.ingest(bytes,'production_snapshot'),/change provenance/);
  assert.equal(fs.readFileSync(path.join(store.directory,meta.path),'utf8'),bytes);
  assert.throws(()=>store.ingest(JSON.stringify({...snapshot(),halted:null})),/completed/);
  assert.throws(()=>store.ingest(JSON.stringify({...snapshot(),events:[]})),/terminal halt/);
});
test('proposal deduplicates, generalizes content and keeps source proof out of runtime records',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store),v=store.propose(p);
  assert.equal(v.quarantined,false);assert.equal(v.experiences.length,1);assert.equal(v.policy_id,configId(v.experiences));
  assert.equal(v.experiences[0].sources,undefined);assert.equal(store.read().experience_records[v.experiences[0].id].sources[0].evidence_ids[0],'E1');
  assert.equal(store.propose(p).id,v.id);assert.equal(store.propose(p).duplicate,true);
  const tampered=structuredClone(p);tampered.experiences[0].lesson+=' modified';delete tampered.experiences[0].id;
  assert.throws(()=>store.propose(tampered),/differs from raw/);
});
test('single-task proposals remain candidates and synthetic or missing artifact learning is quarantined',t=>{
  const {dir,store}=setup(t),initial=store.read().active;
  const p=proposal(dir,store,{synthetic:true}),v=store.propose(p);assert.equal(v.quarantined,true);assert.equal(store.read().active,initial);
  const r=report(dir,store,v);assert.match(store.evaluate(r).reasons[0],/quarantined/);
  assert.throws(()=>store.promote(store.evaluate(r).id),/quarantined/);
  const prod=proposal(dir,store,{task:'prod'});delete prod.analysis.request_path;delete prod.analysis.response_path;
  assert.equal(store.propose(prod).quarantined,true);
});
test('citation rejects fabricated, incomplete and unaccepted semantic outcomes transactionally',t=>{
  const {dir,store}=setup(t),base=proposal(dir,store),before=fs.readFileSync(store.filename,'utf8');
  for(const [change,pattern] of [
    [p=>p.experiences[0].sources[0].evidence_ids=['E9'],/not supplied to analysis/],
    [p=>p.experiences[0].sources[0].event_indices=[1],/matching Monitor/],
    [p=>p.experiences[0].sources[0].outcome='effective',/matching Monitor/],
    [p=>p.experiences[0].sources[0].task_id='other-task',/invalid source citation/],
  ])assert.throws(()=>store.propose(rewriteAnalysis(dir,structuredClone(base),change)),pattern);
  assert.equal(fs.readFileSync(store.filename,'utf8'),before);
  const incomplete=proposal(dir,store,{task:'incomplete',sourceOverride:{evidence:{E1:{executed:true,complete:false,receipt_status:'success'}}}});
  assert.throws(()=>store.propose(incomplete),/complete executed/);
});
test('unknown claims may cite accepted planning, while local refs and coordinate actions never enter shared text',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store);
  rewriteAnalysis(dir,p,x=>Object.assign(x.experiences[0].sources[0],{outcome:'unknown',event_indices:[0],evidence_ids:[]}));
  assert.equal(store.propose(p).quarantined,false);
  assert.throws(()=>record({lesson:'Reuse evidence E1'}),/task-local reference/);
  assert.throws(()=>record({lesson:'click(12, 40)'}),/executable action/);
});
test('promote requires heldout artifacts, rejects leakage; rollback retains archive and active version is immutable',t=>{
  const {dir,store}=setup(t),initial=store.read().active,p=proposal(dir,store),v=store.propose(p),r=report(dir,store,v);
  const leak=structuredClone(r);leak.local_cases[0].task_id='train-a';assert.match(store.evaluate(leak).reasons[0],/leaked/);
  assert.match(store.evaluate({...r,task_cases:[]}).reasons[0],/task-level/);
  const result=store.evaluate(r);assert.equal(result.eligible,true,JSON.stringify(result));store.promote(result.id);
  assert.equal(store.read().active,v.id);assert.throws(()=>store.promote(result.id),/stale/);
  store.rollback(initial);assert.equal(store.read().active,initial);assert.ok(store.read().versions[v.id]);
  assert.throws(()=>store.rollback(initial),/already active/);
});
test('new evidence merges support without growing runtime pool and narrowing replaces entries in a candidate',t=>{
  const {dir,store}=setup(t),v=store.propose(proposal(dir,store));store.promote(store.evaluate(report(dir,store,v)).id);
  const same=store.propose(proposal(dir,store,{task:'support'}));assert.equal(same.unchanged,true);assert.equal(same.id,v.id);
  assert.equal(store.read().experience_records[v.experiences[0].id].sources.length,2);
  const narrow=store.propose(proposal(dir,store,{task:'counterexample',recordOverride:{condition:'A dialog is open and an operation silently requires authentication'},retire_ids:[v.experiences[0].id]}));
  assert.equal(narrow.experiences.length,1);assert.notEqual(narrow.experiences[0].id,v.experiences[0].id);
  assert.equal(store.read().active,v.id);assert.ok(narrow.training_tasks.includes('support'));
  const disable=store.propose(proposal(dir,store,{task:'retirement',retire_ids:[v.experiences[0].id],experiences:false}));
  assert.equal(disable.experiences.length,0);assert.equal(disable.quarantined,false);
});
test('source, learning response and evaluation artifact tampering each block promotion',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store),v=store.propose(p),r=report(dir,store,v),result=store.evaluate(r);
  assert.equal(result.eligible,true);
  const state=store.read(),source=path.join(store.directory,state.sources[p.source_sha256].path);
  const original=fs.readFileSync(source);fs.appendFileSync(source,'x');assert.throws(()=>store.promote(result.id),/source snapshot hash/);fs.writeFileSync(source,original);
  const analysis=state.proposals[v.proposal_id].proposal.analysis,response=path.join(store.directory,analysis.response_path);
  const raw=fs.readFileSync(response);fs.appendFileSync(response,'x');assert.throws(()=>store.promote(result.id),/analysis artifact hash/);fs.writeFileSync(response,raw);
  fs.appendFileSync(path.join(r.evidence_root,r.local_cases[0].candidate.response.path),'x');assert.throws(()=>store.promote(result.id),/artifact hash mismatch/);
  assert.equal(store.read().active,v.parent);
});
test('concurrent lock is preserved and corrupted experience content cannot be loaded',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store);fs.writeFileSync(store.lock,'existing writer');
  assert.throws(()=>store.propose(p),/locked/);assert.equal(fs.readFileSync(store.lock,'utf8'),'existing writer');fs.unlinkSync(store.lock);
  const v=store.propose(p),s=store.read();s.versions[v.id].experiences[0].lesson='tampered';fs.writeFileSync(store.filename,JSON.stringify(s));
  assert.throws(()=>store.read(),/corrupt experience version/);
});
test('raw request must bind the source, preserve shown events and include every cited reference',t=>{
  const {dir,store}=setup(t),base=proposal(dir,store);
  for(const [change,pattern] of [
    [input=>input.source_sha256=hash('other source'),/not bound/],
    [input=>input.events[0].value.role='invented',/differs from frozen/],
    [input=>input.events=input.events.filter(row=>row.index!==2),/not supplied/],
  ]) {
    const p=structuredClone(base),request=JSON.parse(fs.readFileSync(p.analysis.request_path,'utf8'));
    const input=JSON.parse(request.messages[0].content);change(input);request.messages[0].content=JSON.stringify(input);
    const bytes=JSON.stringify(request);p.analysis.request_sha256=hash(bytes);p.analysis.request_path=path.join(dir,hash(bytes)+'.request.json');fs.writeFileSync(p.analysis.request_path,bytes);
    assert.throws(()=>store.propose(p),pattern);
  }
});
test('additional user instructions retain source binding and reject conflicting trajectory payloads',t=>{
  const {dir,store}=setup(t),base=proposal(dir,store);
  function withExtra(extra) {
    const p=structuredClone(base),request=JSON.parse(fs.readFileSync(p.analysis.request_path,'utf8'));
    request.messages.push({role:'user',content:extra});
    const raw=JSON.stringify(request);p.analysis.request_sha256=hash(raw);
    p.analysis.request_path=path.join(dir,hash(raw)+'.request.json');fs.writeFileSync(p.analysis.request_path,raw);return p;
  }
  assert.throws(()=>store.propose(withExtra(JSON.stringify({source_sha256:'other'}))),/multiple trajectory/);
  assert.equal(store.propose(withExtra('Return the requested JSON schema.')).quarantined,false);
});
test('accepted role output citations require actual preceding native acceptance',t=>{
  const {dir,store}=setup(t),source=snapshot('accepted-output');
  source.events.splice(3,0,{type:'collaboration_role_accepted',role:'monitor',step:1,answer:{latest_action:{evidence_id:'E1',outcome:'ineffective'}}});
  const p=proposal(dir,store,{task:source.taskId,sourceOverride:source});rewriteAnalysis(dir,p,x=>x.experiences[0].sources[0].event_indices=[3]);
  assert.equal(store.propose(p).quarantined,false);
  const rejected=snapshot('rejected-output');rejected.events[2]={type:'role_unavailable',role:'monitor',step:1};
  rejected.events.splice(3,0,{type:'collaboration_role_accepted',role:'monitor',step:1,answer:{latest_action:{evidence_id:'E1',outcome:'ineffective'}}});
  const bad=proposal(dir,store,{task:rejected.taskId,sourceOverride:rejected});rewriteAnalysis(dir,bad,x=>x.experiences[0].sources[0].event_indices=[3]);
  assert.throws(()=>store.propose(bad),/accepted native/);
});
test('retirement requires the source task and analysis to have received the active experience',t=>{
  const {dir,store}=setup(t),v=store.propose(proposal(dir,store));store.promote(store.evaluate(report(dir,store,v)).id);
  const p=proposal(dir,store,{task:'unseen-retirement',retire_ids:[v.experiences[0].id],experiences:false});
  const request=JSON.parse(fs.readFileSync(p.analysis.request_path));const input=JSON.parse(request.messages[0].content);
  input.existing_experiences=[];request.messages[0].content=JSON.stringify(input);const raw=JSON.stringify(request);
  p.analysis.request_sha256=hash(raw);p.analysis.request_path=path.join(dir,hash(raw)+'.request.json');fs.writeFileSync(p.analysis.request_path,raw);
  assert.throws(()=>store.propose(p),/not supplied from the source/);
});
test('task-pinned source cannot silently rebase additions or retirements after activation',t=>{
  const {dir,store}=setup(t),base=store.propose(proposal(dir,store));store.promote(store.evaluate(report(dir,store,base)).id);
  const oldAdd=proposal(dir,store,{task:'old-add',recordOverride:{lesson:'Inspect authentication before repeating a dialog route'}});
  const oldRetire=proposal(dir,store,{task:'old-retire',retire_ids:[base.experiences[0].id],experiences:false});
  const next=store.propose(proposal(dir,store,{task:'new-policy',recordOverride:{lesson:'Report contradictory prerequisite observations to the planner'}}));
  store.promote(store.evaluate(report(dir,store,next,'next-evidence')).id);
  const before=store.read();assert.throws(()=>store.propose(oldAdd),/stale task experience version/);
  assert.throws(()=>store.propose(oldRetire),/stale task experience version/);
  assert.deepEqual(store.read(),before);assert.ok(fs.existsSync(path.join(store.directory,before.sources[oldAdd.source_sha256].path)));
});
test('legacy snapshots bootstrap only initial empty baseline and pinned config hash is validated',t=>{
  const {dir,store}=setup(t),p=proposal(dir,store,{sourceOverride:{collaborationEvolution:null}}),v=store.propose(p);
  assert.equal(v.quarantined,false);store.promote(store.evaluate(report(dir,store,v)).id);
  const legacy=proposal(dir,store,{task:'late-legacy',sourceOverride:{collaborationEvolution:null}});
  assert.throws(()=>store.propose(legacy),/legacy source may bootstrap/);
  const corrupt=snapshot('corrupt');corrupt.collaborationEvolution={schema_version:1,mode:'enforce',version_id:hash('wrong'),experiences:[]};
  assert.throws(()=>store.ingest(JSON.stringify(corrupt),'production_snapshot'),/version hash mismatch/);
});
