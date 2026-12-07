import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {advanceReceiptWindow,receiptSignature} from '../src/route-receipts.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

const {records,evidence}=JSON.parse(readFileSync(new URL('fixtures/partial-workspace-plateau.json',import.meta.url)));
const scope=evidence.before, files=evidence.dependenciesBefore, goal=evidence.goalContext;
const call=(i,args=evidence.arguments)=>({name:'bash',callId:'sample-'+i,arguments:args});
function setup() {
  const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true});
  planner.state.phase='solving';
  return planner;
}
function observe(planner,i,changes={}) {
  const c=call(i);
  planner.dispatch(c);
  planner.observe({...structuredClone(evidence),id:'E'+i,callId:c.callId,...changes},goal);
}

test('archived stream of 310 equal measurements is interrupted with other actions available',()=>{
  const planner=setup();
  const observed=[], redirects=[];
  for(let i=records.first;i<=records.last;i++) {
    const decision=planner.before(call(i),scope,goal,null,files);
    if(decision) {
      assert.equal(decision.reason,'route_check_repeated');
      redirects.push(i);
    } else {
      observe(planner,i);
      observed.push(i);
    }
  }
  assert.equal(observed.length,12);
  assert.equal(redirects.length,298);
  assert.equal(redirects[0],24);
  assert.equal(planner.state.receiptGuard.ids.length,12);
  assert.equal(planner.before(call(328,{command:'head result.csv'}),scope,goal,null,files),null);
  assert.equal(planner.before(call(328),scope,'G2@1',null,files),null);
  assert.equal(planner.before(call(328),scope,goal,null,{...files,'new-result':'file:'+'0'.repeat(64)}),null);

  // Explicitly justified sampling still goes through native dispatch and receipts.
  const proposal={tool:'bash',arguments:evidence.arguments,strategy_adjustment:'Measure six additional samples for variability.',evidence_ids:[planner.state.receiptGuard.ids.at(-1)]};
  assert.equal(planner.before(call(328),scope,goal,proposal,files),null);
  observe(planner,328);
  for(let i=329;i<=333;i++) {
    assert.equal(planner.before(call(i),scope,goal,null,files),null);
    observe(planner,i);
  }
  assert.equal(planner.before(call(334),scope,goal,null,files).allowed,false);
});

test('partial observations do not support receipt reuse or survive a changed action, output, file, or execution state',()=>{
  assert.equal(receiptSignature(evidence),null);
  let window;
  for(let i=18;i<=23;i++)window=advanceReceiptWindow(window,{...evidence,id:'E'+i},goal);
  assert.equal(window.count,6);
  const nativeEdit={...evidence,tool:'edit'};
  for(const changes of [nativeEdit,{goalProofs:[{goal_id:'G1'}]},{checkStatus:'public_check_passed'},{complete:false},
      {dependenciesBefore:{}},{dependenciesAfter:{...files,'unreadable':'unknown'}},{jobStage:'launch'},
      {before:'unknown:dynamic_command_state',after:'unknown:dynamic_command_state'},{exitCode:1},{failureObserved:true},
      {dependenciesBefore:{...files,'count':'file:'+'0'.repeat(64)}}])
    assert.equal(advanceReceiptWindow(window,{...evidence,...changes},goal),null);
  for(const changes of [{rawHashes:{...evidence.rawHashes,stdout:'1'.repeat(64)}},
      {arguments:{...evidence.arguments,command:evidence.arguments.command+' '}}])
    assert.equal(advanceReceiptWindow(window,{...evidence,...changes},goal).count,1);
  const planner=setup();
  for(let i=18;i<=23;i++)observe(planner,i);
  observe(planner,24,{tool:'edit'});
  assert.equal(planner.before(call(25),scope,goal,null,files),null);
});

test('the native permission path passes freshly observed target versions and the Monitor retains workspace uncertainty',()=>{
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true}), policy=new Policy();
  task.goals.state.active='G1';
  task.goals.state.items.G1={revision:1,definition:{targets:Object.keys(files)}};
  task.planner.state.phase='solving';
  for(let i=18;i<=23;i++)observe(task.planner,i);
  task.state.dependencies={...files};task.state.scope=scope;
  assert.equal(task.monitorPlateau().workspace_at_review,'changed_or_unknown');
  assert.equal(task.before(call(24),policy,scope,{}).reason,'route_check_repeated');
});
