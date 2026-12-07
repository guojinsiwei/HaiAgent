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

function semanticRecoveryFixture(kind,{verdict='stalled',outcome='ineffective',count=2,receipt='success',plannerBranch=false}={}) {
  const g=structuredClone(BASE_MAIN_WORKFLOW);
  if(plannerBranch) {
    g.entry='semantic_recovery';
    g.nodes.push({id:'semantic_recovery',type:'branch',condition:{kind},on_true:'planner',on_false:'observe_entry'});
  }else g.nodes.find(n=>n.id==='observe_entry').condition={kind};
  const c=cstart(g);contract(c);plan(c);
  for(let i=0;i<count;i++){act(c);c.observe({base64,receipt:{status:receipt,publicMessage:'Synthetic GUI result'}});}
  c.context('monitor');c.apply('monitor',{verdict,reason:'Assess the actual route outcome',evidence_ids:c.state.recent.slice(),
    latest_action:{evidence_id:c.state.recent.at(-1),outcome,reason:'Assess latest GUI action',next_step:'Inspect the intended target before retry'},
    memories:[],collaboration_review:[]});
  return c;
}
function semanticBranch(c) {
  const run=c.mainStart();assert.equal(run.status,'ready');next(c,run);
  return c.state.events.findLast(e=>e.type==='main_workflow_branch'&&e.node_id==='observe_entry').matched;
}

test('semantic recovery graph conditions accept native Monitor evidence without changing the baseline graph',()=>{
  assert.equal(BASE_MAIN_WORKFLOW.nodes.some(n=>n.condition?.kind.startsWith('monitor_')),false);
  for(const kind of ['monitor_latest_ineffective','monitor_stalled']) {
    const c=semanticRecoveryFixture(kind),before=structuredClone(c.state.recoveryItems);
    assert.equal(semanticBranch(c),true);assert.deepEqual(c.state.recoveryItems,before);
  }
});

test('one ineffective action is expressible independently of repeated semantic stall',()=>{
  for(const kind of ['monitor_latest_ineffective','monitor_stalled']) {
    const c=semanticRecoveryFixture(kind,{verdict:'uncertain',count:1});
    assert.equal(semanticBranch(c),kind==='monitor_latest_ineffective');
  }
});

test('a graph-selected semantic branch changes the actual next role without mutating the native schedule',()=>{
  const c=semanticRecoveryFixture('monitor_latest_ineffective',{verdict:'uncertain',count:1,plannerBranch:true});
  const before=structuredClone(c.schedule());assert.equal(before.plan,false);
  const run=c.mainStart(),op=next(c,run);
  assert.equal(op.operation.role,'planner');assert.deepEqual(c.schedule(),before);
  const d=semanticRecoveryFixture('monitor_latest_ineffective',{verdict:'uncertain',outcome:'uncertain',count:1,plannerBranch:true});
  const normal=next(d,d.mainStart());assert.equal(normal.operation.type,'solver');
});

test('same-pixel focus or pending observation does not activate semantic recovery',()=>{
  for(const kind of ['monitor_latest_ineffective','monitor_stalled'])for(const outcome of ['uncertain','pending','effective']) {
    const c=semanticRecoveryFixture(kind,{verdict:'uncertain',outcome});
    assert.equal(c.state.evidence.E2.image_identity_equal,true);assert.equal(semanticBranch(c),false);
  }
});

test('redundant edit during overall progress does not claim repeated semantic stall',()=>{
  const c=semanticRecoveryFixture('monitor_stalled',{verdict:'progress'});
  assert.equal(c.state.recoveryItems.at(-1).status,'pending');assert.equal(semanticBranch(c),false);
});

test('semantic recovery rejects old observations, switched routes and completed verification',()=>{
  const changes=[
    c=>c.observe({base64}),
    c=>{c.planner.state.active='D2';},
    c=>{c.event('semantic_route_selected',{from:'D1',to:'D2'});c.event('semantic_route_selected',{from:'D2',to:'D1'});},
    c=>{c.verification.state.phase='verified';},
  ];
  for(const kind of ['monitor_latest_ineffective','monitor_stalled'])for(const change of changes) {
    const c=semanticRecoveryFixture(kind);change(c);assert.equal(semanticBranch(c),false);
  }
});

test('resolved or absent recovery items cannot revive an ineffective-action branch',()=>{
  for(const kind of ['monitor_latest_ineffective','monitor_stalled'])for(const status of ['resolved','superseded_by_effective_action',null]) {
    const c=semanticRecoveryFixture(kind);
    if(status===null)c.state.recoveryItems=[];else c.state.recoveryItems.at(-1).status=status;
    assert.equal(semanticBranch(c),false);
  }
});

test('Monitor recovery requires accepted feedback and actual completed GUI evidence',()=>{
  const changes=[
    c=>{c.state.events=c.state.events.filter(e=>!(e.type==='role_applied'&&e.role==='monitor'));},
    c=>{c.state.evidence.E2.complete=false;},
    c=>{c.state.evidence.E2.executed=false;},
    c=>{c.state.evidence.E2.receipt_status='failure';},
    c=>{c.state.transitions.at(-1).after='F1';},
    c=>{c.roleError('monitor','Synthetic rejected Monitor reply');},
  ];
  for(const kind of ['monitor_latest_ineffective','monitor_stalled'])for(const change of changes) {
    const c=semanticRecoveryFixture(kind);change(c);assert.equal(semanticBranch(c),false);
  }
});

test('semantic stall counts distinct executed evidence on the active route',()=>{
  for(const change of [c=>{c.state.evidence.E1.semanticRoute='D0';},
    c=>{c.state.feedback.at(-1).evidence_ids=['E2','E2'];},
    c=>{c.state.evidence.E1.receipt_status='failure';}]) {
    const c=semanticRecoveryFixture('monitor_stalled');change(c);assert.equal(semanticBranch(c),false);
  }
});

test('real subsequent effective Monitor feedback supersedes the prior recovery',()=>{
  const c=semanticRecoveryFixture('monitor_latest_ineffective');act(c);c.observe({base64});
  c.context('monitor');c.apply('monitor',{verdict:'progress',reason:'Target accepted the repaired action',evidence_ids:['E3'],
    latest_action:{evidence_id:'E3',outcome:'effective',reason:'The expected target result is visible'},memories:[],collaboration_review:[]});
  assert.equal(c.state.recoveryItems.at(-1).status,'superseded_by_effective_action');assert.equal(semanticBranch(c),false);
});

test('main graph strict schema includes actual solver, dispatch, observation and terminal operations',()=>{
  assert.equal(BASE_MAIN_WORKFLOW.hook,'agent_main');assert.equal(BASE_MAIN_WORKFLOW.nodes.length,41);
  assert.ok(!BASE_MAIN_WORKFLOW.nodes.some(n=>n.type==='failure_review'));
  assert.deepEqual(validateWorkflow(BASE_MAIN_WORKFLOW),BASE_MAIN_WORKFLOW);
  for(const key of ['max_steps','max_role_calls','max_solver_calls','max_model_requests'])assert.throws(()=>validateMainWorkflow({...BASE_MAIN_WORKFLOW,[key]:1000}),/invalid/);
  const bad=structuredClone(BASE_MAIN_WORKFLOW);bad.nodes.find(n=>n.id==='solver').code='arbitrary()';assert.throws(()=>validateMainWorkflow(bad),/fields/);
  const detached=structuredClone(BASE_MAIN_WORKFLOW);detached.nodes.push({id:'unreachable',type:'end'});assert.throws(()=>validateMainWorkflow(detached),/unreachable/);
  assert.deepEqual(mainNodeEdges(BASE_MAIN_WORKFLOW.nodes.find(n=>n.id==='solver')),['dispatch','capture','failure_recover','solver_recover']);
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
