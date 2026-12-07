import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {configId} from '../src/collaboration-experience.mjs';
import {validateWorkflow,WORKFLOW_LIMITS} from '../src/workflow-evolution.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const options={taskId:'synthetic-workflow-runtime',instruction:'Save report in editor',structuredContext:true,adaptiveRecovery:true};
const end={id:'end',type:'end'};
const role=(id,name='monitor',on_success='end',on_failure='end')=>({id,type:'role',role:name,on_success,on_failure});
const branch=(id,kind,on_true,on_false='end',name)=>({id,type:'branch',condition:{kind,...(name?{role:name}:{})},on_true,on_false});
const fetch=(next='retry',source='missing_role_evidence',name='planner')=>({id:'fetch',type:'retrieve_evidence',source,role:name,max_items:4,next});
const graph=(nodes,entry=nodes[0].id,extra={})=>({schema_version:1,hook:'before_solver',entry,max_steps:12,max_role_calls:2,nodes,...extra});
const recovery=graph([branch('failed','role_failed','fetch','end','planner'),fetch(),
  branch('retrieved','evidence_retrieved','retry'),role('retry','planner'),end]);
// Connect retrieval through an explicit branch so missing references never force a retry.
recovery.nodes.find(n=>n.id==='fetch').next='retrieved';
const cfg=(workflow,mode='enforce')=>({schema_version:1,mode,version_id:configId([],null,workflow),experiences:[],...(workflow?{workflow}:{})});
function initialPlan() {
  return {task_model:{problem:options.instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Report can be saved from editor',mechanism:'Inspect editor save menu',target:'editor',
      steps:['Inspect save menu','Check filename'],progress_signal:'Report filename visible',abandon_when:'Save dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'Editor visible',evidence_ids:[]}],
    evidence_ids:[],reason:'Inspect report',collaboration_review:[]};
}
function start(workflow=recovery,mode='enforce',extra={}) {
  const c=new SUZController({...options,...extra,collaborationEvolution:workflow===undefined?null:cfg(workflow,mode)});
  c.observe({base64});c.context('planner');c.apply('planner',initialPlan());
  c.recover('contract','Synthetic fixture retains the native original-task obligation');
  return c;
}
function action(c,n=1) {
  c.context('solver');c.propose({actions:[`pyautogui.click(${20+n},20)`],description:`Inspect editor location ${n}`});
  c.observe({base64,receipt:{status:'unknown',publicMessage:'Test observation; no GUI operation'}});
}
function populated(workflow=recovery,mode='enforce') {
  const c=start(workflow,mode);for(let i=0;i<9;i++)action(c,i);return c;
}
function pointer(run){return {run_id:run.run_id,frame_id:run.frame_id};}
function next(c,run){return c.workflowNext(pointer(run));}
function record(c,op,ok,skipped=false){return c.workflowRecord({...pointer(op),token:op.token,ok,skipped});}
function failedReference(c,id='E1') {
  c.planner.queue('loop',[id]);c.context('planner');
  const value=retainedPlan(c,id);
  let reason;try{c.apply('planner',value);}catch(error){reason=error.message;}
  assert.match(reason??'',/unknown or missing evidence IDs/);c.roleError('planner',reason);return value;
}
function retainedPlan(c,id='E1') {
  const mechanism='Inspect export dialog for an alternative report-saving path';
  return {new_routes:[{id:'N1',hypothesis:'Export dialog may provide the missing report-saving path',mechanism,target:'export dialog',
      steps:['Open export dialog','Inspect output filename'],progress_signal:'Output filename visible',abandon_when:'Export unavailable',evidence_ids:[id]}],
    evaluations:[{route_id:c.planner.state.active,suitability:.4,disposition:'retain',reason:'Prior route needs rechecking',evidence_ids:[id]},
      {route_id:'N1',suitability:.9,disposition:'retain',reason:'Archived observation supports checking export',evidence_ids:[id]}],
    contrast:{dimension:'mechanism',previous:c.planner.active().mechanism,next:mechanism,reason:'Check an alternative save path'},
    evidence_ids:[id],reason:'Reconsider the route using original archived evidence',diagnosis:{alternatives:[{hypothesis:'Relevant observation omitted',
      check:'Inspect original archived observation',difference:'Restoring the original evidence permits checking the same route',evidence_ids:[id]}]},collaboration_review:[]};
}
function monitor(c) {
  const id=c.state.recent.at(-1);c.context('monitor');
  c.apply('monitor',{verdict:'uncertain',reason:'Report remains unverified',evidence_ids:[id],memories:[],
    latest_action:{evidence_id:id,outcome:'uncertain',reason:'Needs visible check',next_step:'Inspect editor'},collaboration_review:[]});
}

test('strict graph schema permits rewiring and bounded cycles and rejects arbitrary actions',()=>{
  assert.equal(validateWorkflow(null),null);
  assert.deepEqual(validateWorkflow(recovery).nodes.map(n=>n.id),['end','failed','fetch','retrieved','retry']);
  assert.notEqual(configId([],null,recovery),configId([]));
  assert.equal(configId([],null,null),configId([]));
  const cycle=graph([branch('loop','always','loop'),end]);assert.ok(validateWorkflow(cycle));
  for(const bad of [
    {...recovery,max_steps:WORKFLOW_LIMITS.steps+1},{...recovery,max_role_calls:4},
    {...recovery,code:'console.log(1)'},graph([{id:'x',type:'shell',next:'end'},end]),
    graph([role('x','solver'),end]),graph([role('x','planner','missing'),end]),
    graph([branch('loop','always','loop','loop')]),graph([end,role('unreachable')]),
    graph([branch('x','model_says_complete','end'),end]),
  ])assert.throws(()=>validateWorkflow(bad),/workflow:/);
});

test('no-workflow configurations preserve native contexts and schedules exactly',()=>{
  const a=start(null),b=start(null);
  assert.deepEqual(a.workflowStart(),{status:'disabled'});
  assert.equal(a.state.workflowExecution,undefined);
  assert.deepEqual(a.snapshot(),b.snapshot());
  for(const name of ['planner','solver','monitor','converter','critic'])assert.deepEqual(a.context(name),b.context(name));
  assert.deepEqual(a.schedule(),b.schedule());
});

test('shadow records an observation without role calls or evidence/context mutation',()=>{
  const a=populated(recovery,'shadow'),b=populated(null);
  const native=a.context('planner');failedReference(a);failedReference(b);
  const error=structuredClone(a.state.activeRoleErrors),run=a.workflowStart();
  assert.equal(run.outcome,'completed');assert.equal(run.reason,'shadow_no_execution');assert.equal(run.role_calls,0);
  assert.deepEqual(a.state.activeRoleErrors,error);assert.deepEqual(a.context('planner'),b.context('planner'));
  assert.deepEqual(a.context('planner').images,native.images);
  assert.equal(a.state.events.some(e=>e.type==='workflow_evidence_retrieved'),false);
});

test('normal branch performs zero additional calls and cannot claim GUI task completion',()=>{
  const c=populated(),schedule=c.schedule(),run=c.workflowStart(),done=next(c,run);
  assert.equal(done.outcome,'completed');assert.equal(done.role_calls,0);assert.deepEqual(c.schedule(),schedule);
  assert.equal(c.state.review,null);assert.equal(c.state.pendingAction,null);
  assert.equal(c.workflowStart().reason,'already_run');
});

test('production missing-reference failure retrieves original evidence and admits the same Planner output',()=>{
  const c=populated(),before=c.context('planner');assert.equal(Object.hasOwn(before.payload.evidence,'E1'),false);
  const candidate=failedReference(c),archive=structuredClone(c.state.evidence),frames=structuredClone(c.state.frames);
  const run=c.workflowStart(),op=next(c,run);
  assert.equal(op.status,'operation');assert.equal(op.operation.role,'planner');assert.equal(op.operation.retry_after_retrieval,true);
  assert.deepEqual(op.operation.evidence_ids,['E1']);
  const request=c.context('planner');assert.deepEqual(request.payload.evidence.E1,archive.E1);
  assert.ok(request.images.some(i=>i.id==='F0'));assert.ok(request.images.some(i=>i.id==='F1'));
  assert.equal(request.payload.frame_id,before.payload.frame_id);assert.deepEqual(c.state.frames,frames);
  c.apply('planner',candidate);assert.equal(record(c,op,true).status,'ready');
  assert.equal(next(c,run).outcome,'completed');assert.equal(c.state.activeRoleErrors.planner,undefined);
  assert.deepEqual(c.state.evidence,archive);assert.equal(c.state.pendingAction,null);
});

test('references not present in the task archive and arbitrary E-like prose cannot authorize retry',()=>{
  for(const reason of ['unknown or missing evidence IDs; {"invalid_ids":["E999"],"allowed_ids":["E1"]}',
    'Please retry E1 because of a generic planning error','unknown or missing evidence IDs; {"received":["E1"],"invalid_ids":[]}']) {
    const c=populated();c.context('planner');c.roleError('planner',reason);const run=c.workflowStart(),done=next(c,run);
    assert.equal(done.status,'done');assert.equal(done.outcome,'completed');assert.equal(done.role_calls,0);
    assert.deepEqual(c.state.workflowExecution.supplemental.planner,[]);
  }
});

test('stale same-role errors stop triggering when observation or route changes',()=>{
  const c=populated();failedReference(c);action(c,20);let run=c.workflowStart();assert.equal(next(c,run).role_calls,0);
  failedReference(c);c.event('semantic_route_selected',{from:'D1',to:'D2'});
  // A fresh frame is required to start a second workflow; use a distinct controller for route invalidation.
  const d=populated();failedReference(d);d.event('semantic_route_selected',{from:'D1',to:'D2'});
  run=d.workflowStart();assert.equal(next(d,run).role_calls,0);
});

test('explicit retrieval source can reintroduce only existing same-route archived transitions',()=>{
  const g=graph([fetch('end','recent_route'),end]),c=populated(g),before=c.context('planner');
  const run=c.workflowStart();assert.equal(next(c,run).outcome,'completed');
  const ids=c.state.workflowExecution.last_retrieved;
  assert.ok(ids.length>0&&ids.length<=4);
  for(const id of ids){assert.equal(Object.hasOwn(before.payload.evidence,id),false);assert.deepEqual(c.context('planner').payload.evidence[id],c.state.evidence[id]);}
});

test('rewiring graph edges changes real accepted role sequence',()=>{
  const g=graph([branch('choose','always','review'),role('review','monitor','again'),role('again','planner'),end]);
  const c=populated(g),run=c.workflowStart(),first=next(c,run);assert.equal(first.operation.role,'monitor');
  monitor(c);record(c,first,true);const second=next(c,run);assert.equal(second.operation.role,'planner');
  c.roleError('planner','Synthetic rejected native planner output');record(c,second,false);
  assert.equal(next(c,run).outcome,'completed');
  assert.deepEqual(c.state.events.filter(e=>e.type==='workflow_role_completed').map(e=>[e.role,e.ok]),[['monitor',true],['planner',false]]);
});

test('branch-only cycles terminate at hard step limit without altering native controller state',()=>{
  const c=populated(graph([branch('loop','always','loop'),end], 'loop',{max_steps:3,max_role_calls:0}));
  const native=c.context('solver'),run=c.workflowStart(),done=next(c,run);
  assert.equal(done.outcome,'aborted');assert.equal(done.reason,'step_limit');assert.equal(done.steps,3);assert.equal(done.role_calls,0);
  assert.deepEqual(c.context('solver'),native);
});

test('role cycles are bounded separately from graph steps',()=>{
  const c=populated(graph([role('loop','monitor','loop'),end],'loop',{max_role_calls:2})),run=c.workflowStart();
  for(let i=0;i<2;i++){const op=next(c,run);assert.equal(op.status,'operation');monitor(c);record(c,op,true);}
  const done=next(c,run);assert.equal(done.outcome,'aborted');assert.equal(done.reason,'role_call_limit');assert.equal(done.role_calls,2);
});

test('unchanged failures follow failure edge without repeatedly invoking roles',()=>{
  const c=populated(graph([role('retry','planner','end','retry'),end]));c.roleError('planner','No valid plan');
  const run=c.workflowStart(),done=next(c,run);assert.equal(done.reason,'step_limit');assert.equal(done.role_calls,0);
});

test('host cannot claim success without native apply or replay an unconsumed role token',()=>{
  const g=graph([role('review'),end]),c=populated(g),run=c.workflowStart(),op=next(c,run);
  assert.equal(record(c,op,true).outcome,'aborted');assert.equal(c.state.review,null);
  const d=populated(g),other=d.workflowStart();next(d,other);
  assert.equal(next(d,other).outcome,'aborted');assert.equal(d.state.workflowExecution.role_calls,1);
});

test('consumed tokens, wrong frame and runtime graph mutation all fail closed',()=>{
  const g=graph([role('review'),end]);
  const c=populated(g),run=c.workflowStart(),op=next(c,run);monitor(c);record(c,op,true);
  assert.match(record(c,op,true).reason,/consumed/);
  const d=populated(g),drun=d.workflowStart();
  assert.match(d.workflowNext({...pointer(drun),frame_id:'F999'}).reason,/frame mismatch/);
  const e=populated(g),erun=e.workflowStart();e.collaborationEvolution.workflow.max_steps++;
  assert.match(next(e,erun).reason,/pinned graph/);
});

test('native verification, route execution, experiments and contract gates prevent workflow entry',()=>{
  const c=start(graph([role('review'),end]),'enforce',{activeVerification:true});c.verification.state.phase='verifying';
  assert.equal(c.workflowStart().reason,'boundary_guard:verification');
  const d=start(graph([role('review'),end]));d.routeExecution={pending:()=>true};
  assert.equal(d.workflowStart().reason,'boundary_guard:route_execution');
  const e=start(graph([role('review'),end]));e.controls={state:{activeExperiment:{id:'X1'}}};
  assert.equal(e.workflowStart().reason,'boundary_guard:active_experiment');
  const f=start(graph([role('review'),end]));f.state.contractReady=false;
  assert.equal(f.workflowStart().reason,'boundary_guard:contract_required');
});

test('fresh observations expire supplements and prevent continuation after an interaction',()=>{
  const c=populated();failedReference(c);const run=c.workflowStart();next(c,run);
  c.observe({base64});assert.equal(Object.hasOwn(c.context('planner').payload.evidence,'E1'),false);
  assert.match(next(c,run).reason,/observation changed/);
});

test('checkpoint restoration seals progress and never reissues pending calls',()=>{
  const c=populated();failedReference(c);const run=c.workflowStart();next(c,run);const snapshot=c.snapshot();
  const restored=new SUZController({...options,collaborationEvolution:cfg(recovery),state:snapshot});
  assert.equal(restored.state.workflowExecution.outcome,'aborted');
  assert.equal(restored.workflowStart().reason,'already_run');
  const corrupt=c.snapshot();corrupt.workflowExecution.role_calls=0;
  assert.throws(()=>new SUZController({...options,collaborationEvolution:cfg(recovery),state:corrupt}),/checksum mismatch/);
  assert.throws(()=>new SUZController({...options,collaborationEvolution:cfg(graph([end])),state:c.snapshot()}),/pinned/);
});

test('runtime state corruption discards injected evidence and returns native context',()=>{
  const c=populated();failedReference(c);const run=c.workflowStart();next(c,run);
  c.state.workflowExecution.supplemental.planner.push('E999');const request=c.context('planner');
  assert.equal(Object.hasOwn(request.payload.evidence,'E1'),false);assert.equal(Object.hasOwn(request.payload.evidence,'E999'),false);
  assert.equal(c.state.workflowExecution.outcome,'aborted');
});
