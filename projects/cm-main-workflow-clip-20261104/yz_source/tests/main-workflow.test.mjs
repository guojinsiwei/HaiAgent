import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {configId} from '../src/collaboration-experience.mjs';
import {BASE_MAIN_WORKFLOW,validateMainWorkflow,mainNodeEdges} from '../src/main-workflow.mjs';
import {validateWorkflow} from '../src/workflow-evolution.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const instruction='Inspect editor';
function options(g=BASE_MAIN_WORKFLOW,mode='enforce') {return {taskId:'synthetic-main',instruction,structuredContext:true,adaptiveRecovery:true,activeVerification:true,
  collaborationEvolution:{schema_version:1,mode,version_id:configId([],null,g),experiences:[],workflow:g}};}
const cstart=(g=BASE_MAIN_WORKFLOW,mode='enforce')=>{const c=new SUZController(options(g,mode));c.observe({base64});return c;};
const ptr=x=>({run_id:x.run_id,frame_id:x.frame_id});
const next=(c,x)=>c.mainNext(ptr(x));
const record=(c,x,outcome)=>c.mainRecord({...ptr(x),token:x.token,outcome});
function converter(c) {
  const ctx=c.context('converter');assert.equal(ctx.payload.batch.size,0);
  c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'document',visible_facts:['Editor visible'],unknowns:[]},transitions:[],segments:[]});
}
function contract(c) {c.context('critic','plan');c.apply('critic',{obligations:[{id:'G1',quote:'editor',predicate:'editor inspected'}]},'plan');}
function plan(c) {
  c.context('planner');c.apply('planner',{task_model:{problem:instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Inspect visible editor',mechanism:'Inspect menu',target:'editor',steps:['Inspect menu','Check view'],
      progress_signal:'Menu visible',abandon_when:'Menu unavailable',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'Editor visible',evidence_ids:[]}],evidence_ids:[],reason:'Inspect editor',collaboration_review:[]});
}
function reachSolver(c) {
  const run=c.mainStart();let op=next(c,run);assert.equal(op.operation.role,'converter');converter(c);record(c,op,'success');
  op=next(c,run);assert.equal(op.operation.stage,'plan');contract(c);record(c,op,'success');
  op=next(c,run);assert.equal(op.operation.role,'planner');plan(c);record(c,op,'success');
  op=next(c,run);assert.equal(op.operation.type,'solver');return {run,op};
}
function act(c) {c.context('solver');return c.propose({actions:['pyautogui.click(20,20)'],description:'Inspect editor'});}

test('main graph strict schema includes actual solver, dispatch, observation and terminal operations',()=>{
  assert.equal(BASE_MAIN_WORKFLOW.hook,'agent_main');assert.equal(BASE_MAIN_WORKFLOW.nodes.length,42);
  assert.deepEqual(validateWorkflow(BASE_MAIN_WORKFLOW),BASE_MAIN_WORKFLOW);
  for(const key of ['max_steps','max_role_calls','max_solver_calls','max_model_requests'])assert.throws(()=>validateMainWorkflow({...BASE_MAIN_WORKFLOW,[key]:1000}),/invalid/);
  const bad=structuredClone(BASE_MAIN_WORKFLOW);bad.nodes.find(n=>n.id==='solver').code='arbitrary()';assert.throws(()=>validateMainWorkflow(bad),/fields/);
  const detached=structuredClone(BASE_MAIN_WORKFLOW);detached.nodes.push({id:'unreachable',type:'end'});assert.throws(()=>validateMainWorkflow(detached),/unreachable/);
  assert.deepEqual(mainNodeEdges(BASE_MAIN_WORKFLOW.nodes.find(n=>n.id==='solver')),['dispatch','capture','failure_review','solver_recover']);
});

test('main graph owns initial Converter, contract, Planner and Solver invocation order',()=>{
  const c=cstart();reachSolver(c);
  assert.deepEqual(c.state.events.filter(e=>e.type==='main_workflow_operation').map(e=>[e.operation_type,e.role??null,e.stage??null]),
    [['role','converter',null],['role','critic','plan'],['role','planner',null],['solver',null,null]]);
});

test('rewiring main monitor/plan branch can skip the original Planner invocation',()=>{
  const g=structuredClone(BASE_MAIN_WORKFLOW);const b=g.nodes.find(n=>n.id==='plan_needed');b.condition={kind:'role_failed',role:'planner'};
  const c=cstart(g),run=c.mainStart();let op=next(c,run);converter(c);record(c,op,'success');op=next(c,run);contract(c);record(c,op,'success');
  op=next(c,run);assert.equal(op.operation.type,'solver');assert.equal(c.state.lastPlan,-1);
});

test('dispatch yields once and resumes at graph edge only after native new observation',()=>{
  const c=cstart(),{run,op}=reachSolver(c);record(c,op,'action');const dispatch=next(c,run);assert.equal(dispatch.operation.type,'dispatch');
  act(c);record(c,dispatch,'success');const wait=next(c,run);assert.equal(wait.status,'waiting_observation');
  assert.equal(c.mainStart().status,'waiting_observation');assert.equal(c.state.mainWorkflowExecution.cursor,'observe_entry');
  c.observe({base64,receipt:{status:'unknown',publicMessage:'Synthetic observation, no GUI'}});
  const resumed=c.mainStart();assert.equal(resumed.status,'ready');assert.notEqual(resumed.frame_id,run.frame_id);
  assert.equal(c.state.pendingAction,null);assert.equal(resumed.steps,0);
  const nextop=next(c,resumed);assert.equal(nextop.operation.role,'monitor');
});

test('success and failure tokens require native controller outcomes',()=>{
  for(const outcome of ['success','failure']) {
    const c=cstart(),run=c.mainStart(),op=next(c,run);const reply=record(c,op,outcome);assert.equal(reply.status,'aborted');
    assert.match(reply.reason,outcome==='success'?/native acceptance/:/native error/);
  }
});

test('dispatch cannot be acknowledged without a production dispatch',()=>{
  const c=cstart(),{run,op}=reachSolver(c);record(c,op,'action');const dispatch=next(c,run);
  assert.equal(record(c,dispatch,'success').status,'aborted');assert.equal(c.state.pendingAction,null);
});

test('fake completion and direct graph end cannot bypass native goal gate',()=>{
  const g=structuredClone(BASE_MAIN_WORKFLOW);g.nodes.find(n=>n.id==='solver').on_done='finish_success';
  // All nodes remain reachable via independent baseline paths except capture;
  // keep capture reachable from error solely for this adversarial graph fixture.
  g.nodes.find(n=>n.id==='solver').on_error='capture';
  const c=cstart(g),{run,op}=reachSolver(c);record(c,op,'done');const finish=next(c,run);
  assert.equal(finish.operation.type,'finalize');assert.equal(c.propose({actions:['DONE'],description:'Unproved candidate'}).allowed,false);
  c.halt('forged_success');assert.equal(record(c,finish,'success').status,'aborted');
});

test('replayed role tokens, mid-operation observation drift and corrupted checkpoint stop',()=>{
  const c=cstart(),run=c.mainStart(),op=next(c,run);converter(c);record(c,op,'success');assert.equal(record(c,op,'success').status,'aborted');
  const d=cstart(),r=d.mainStart(),o=next(d,r);d.observe({base64});assert.equal(record(d,o,'failure').status,'aborted');
  const e=cstart();e.mainStart();const state=e.snapshot();state.mainWorkflowExecution.cursor='solver';
  assert.throws(()=>new SUZController({...options(),state}),/checkpoint/);
});

test('checkpoint never reissues an in-flight model operation',()=>{
  const c=cstart(),run=c.mainStart();next(c,run);const restored=new SUZController({...options(),state:c.snapshot()});
  assert.equal(restored.state.mainWorkflowExecution.status,'aborted');assert.match(restored.state.mainWorkflowExecution.reason,/reconciliation/);
});

test('shadow main graph performs no operation and requires ordinary host path',()=>{
  const c=cstart(BASE_MAIN_WORKFLOW,'shadow');assert.deepEqual(c.mainStart(),{status:'disabled',reason:'shadow'});
  assert.equal(c.state.mainWorkflowExecution,undefined);
});

test('bounded branch cycles cannot run indefinitely',()=>{
  const g=structuredClone(BASE_MAIN_WORKFLOW);const entry=g.nodes.find(n=>n.id==='observe_entry');entry.on_true='observe_entry';entry.on_false='convert';g.max_steps=3;
  const c=cstart(g),run=c.mainStart(),reply=next(c,run);assert.equal(reply.status,'aborted');assert.match(reply.reason,/step limit/);
});

test('role and Solver limits are enforced by graph interpreter independently of host',()=>{
  const g=structuredClone(BASE_MAIN_WORKFLOW);g.max_role_calls=1;
  const c=cstart(g),run=c.mainStart(),op=next(c,run);converter(c);record(c,op,'success');
  assert.match(next(c,run).reason,/role call limit/);
  const h=structuredClone(BASE_MAIN_WORKFLOW);h.max_solver_calls=1;
  const d=cstart(h),first=reachSolver(d);record(d,first.op,'error');const recover=next(d,first.run);
  assert.equal(recover.operation.type,'recover');d.recover('solver_protocol','Synthetic protocol failure');record(d,recover,'success');
  assert.match(next(d,first.run).reason,/solver call limit/);
});

test('changing main graph during task rejects checkpoint and version pin',()=>{
  const c=cstart();c.mainStart();const g=structuredClone(BASE_MAIN_WORKFLOW);g.max_role_calls=15;
  assert.throws(()=>new SUZController({...options(g),state:c.snapshot()}),/pinned/);
});
