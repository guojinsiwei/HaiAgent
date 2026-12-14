import test from 'node:test';
import assert from 'node:assert/strict';
import {fixedReviewPolicy, parseReviewPolicy, reviewPolicyId, reviewTimingDecision} from '../src/review-timing.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {extractOutcome} from '../src/terminal.mjs';
import {Policy, actionKey, configuration} from '../src/policy.mjs';
import {FullTask} from '../src/full-task.mjs';

function check(n, failures, {scope = 'pytest tests/unit', total = 10} = {}) {
  const call = {name: 'bash', callId: 'call-' + n, arguments: {command: scope}};
  const summary = [failures && failures + ' failed', total - failures && (total - failures) + ' passed'].filter(Boolean).join(', ');
  const cases = Array.from({length: failures}, (_, i) => 'FAILED tests/unit.py::test_' + i);
  const observation = {executed: true, complete: true, exitCode: failures ? 1 : 0,
    stdout: [...cases, '==== ' + summary + ' in ' + n + '.01s ===='].join('\n'), stderr: ''};
  return {...extractOutcome(call.arguments, observation), id: 'E' + n, callId: call.callId,
    arguments: call.arguments, command: scope, key: actionKey(call), tool: 'bash'};
}
const decide = (rows, steps, policy = fixedReviewPolicy) =>
  reviewTimingDecision({rows, policy, actionsSinceReview: steps, window: 12});

test('policy files contain one bounded timing parameter and the native baseline has its own identity', () => {
  assert.equal(reviewPolicyId(null), 'native');
  assert.equal(reviewPolicyId({stallThreshold: 3, version: 1}), reviewPolicyId(fixedReviewPolicy));
  for (const x of [null, {}, {...fixedReviewPolicy, task: 'a'}, {...fixedReviewPolicy, stallThreshold: 99}])
    assert.throws(() => parseReviewPolicy(x));
});

test('comparable completed pytest summaries postpone a window only for recent improvement', () => {
  const rows = [check(1, 8), check(2, 2)];
  assert.equal(decide(rows, 12).reason, 'fewer_failed_checks');
  assert.equal(decide(rows, 12).action, 'continue');
  assert.deepEqual(decide(rows, 12).evidenceIds, ['E1', 'E2']);
  assert.equal(decide(rows, 24).action, 'review');
  assert.equal(decide([...rows, check(3, 2)], 13).action, 'review');
  assert.equal(decide([check(1, 8), check(2, 0)], 12).action, 'continue');
  assert.equal(decide([check(1, 0), check(2, 0)], 12).action, 'review');
  assert.equal(decide([check(1, 8), check(2, 2, {total: 3})], 12).action, 'review');
  assert.equal(decide([check(1, 8), check(2, 2, {scope: 'pytest tests/one'})], 12).action, 'review');
  const reads = [3, 4, 5].map(n => ({id: 'E' + n, executed: true, complete: true, tool: 'read'}));
  assert.equal(decide([...rows, ...reads], 12).action, 'review');
});

test('persistent failure can trigger an early ordinary review; unknown receipts keep native timing', () => {
  const repeated = [1, 2, 3].map(n => check(n, 2));
  assert.equal(decide(repeated, 3).action, 'review');
  const patient = decide(repeated, 3, {version: 1, stallThreshold: 4});
  assert.deepEqual([patient.action, patient.fixedAction, patient.nativeAction], ['continue','review','continue']);
  for (const options of [{executed: false}, {complete: false}, {nativeToolError: true}, {jobStage: 'launch'}]) {
    const partial = repeated.map(row => ({...row,...options}));
    assert.equal(decide(partial, 3).action, 'continue');
  }
  assert.equal(decide(repeated.map(r => ({...r, category: 'generic', command:'echo ok', stdout:'ok', stderr:'', exitCode:0, before:'a', after:'b'})), 12).action, 'review');
});

test('a public check must transition on the identical definition to postpone review', () => {
  const checkRow = (n, passed, scope='definition-sha') => ({
    ...check(n,passed ? 0 : 1), command:'node verify.mjs', category:'generic',
    stdout:passed?'requirement satisfied':'requirement missing',
    reviewChecks:[{scope,passed}]
  });
  assert.equal(decide([checkRow(1,false),checkRow(2,true)],12).reason,'public_check_recovered');
  assert.equal(decide([checkRow(1,true),checkRow(2,true)],12).action,'review');
  assert.equal(decide([checkRow(1,false),checkRow(2,true,'revised')],12).action,'review');
  assert.equal(decide([checkRow(1,false),{...checkRow(2,true),nativeToolError:true}],12).action,'review');
  const subset = {...check(2,0),stdout:'===== 2 passed in 0.10s =====\nRemaining tests were interrupted'};
  assert.equal(decide([check(1,8),subset],12).action,'review');
});

test('native registered goal assertions reach the scheduler through the FullTask receipt path', () => {
  const task = new FullTask({semanticPlannerEnabled:true, semanticRouteWindow:2, reviewTimingPolicy:fixedReviewPolicy});
  const policy = new Policy();
  task.planner.state.routes.push({id:'D1',executions:0,reviewed_at:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
  task.planner.select('D1',0,{});
  const args = {command:'node verify.mjs'};
  task.goals.define({subgoal_plan:[{id:'G1',title:'parser',acceptance:'header matches the public fixture',
    depends_on:[],targets:['parser.js'],verification:{arguments:args,stdout_contains:['header matches']}}]});
  const deps = {'parser.js':'file:same'};
  for (const [i,stdout] of ['header missing','header matches'].entries()) {
    const call = {name:'bash',callId:'native-'+i,arguments:args};
    task.planner.dispatch(call);
    task.observe(call,{executed:true,complete:true,exitCode:0,stdout,stderr:''},
      'sha256:current','sha256:current',deps,deps,policy,'raw');
  }
  task.planner.tick(policy,task.state.evidence,[],2);
  const events = task.planner.drain();
  assert.deepEqual(events.filter(x=>x.event==='delta_review_check_observed').map(x=>x.checks[0].passed),[false,true]);
  const decision = events.find(x=>x.event==='delta_review_timing');
  assert.equal(decision.reason,'public_check_recovered');
  assert.equal(task.planner.state.pending,null);
});

test('a launch failure followed by native inspection requests review and retires on repair or recheck', () => {
  const missing = {...check(1,1), command:'./sim 208 && python3 --version',category:'generic',
    exitCode:127,stdout:'',stderr:'bash: line 1: ./sim: No such file or directory',before:'sha256:1',after:'sha256:1'};
  const inspect = ['grep','read','read'].map((tool,i) =>
    ({id:'E'+(i+2),tool,executed:true,complete:true,before:'sha256:1',after:'sha256:1'}));
  const trace = [missing,...inspect];
  assert.equal(decide(trace,4).reason,'unresolved_diagnostic');
  assert.deepEqual(decide(trace,4).evidenceIds,['E1','E2','E3','E4']);
  const truncated = [missing,{...inspect[0],complete:false,executionStatus:'native_tool_returned',displayPartial:true},...inspect.slice(1)];
  assert.deepEqual(decide(truncated,4).partialInspectionIds,['E2']);
  assert.equal(decide([missing,...inspect.map(r => ({...r,before:'sha256:new',after:'sha256:new'}))],4).action,'continue');
  assert.equal(decide(trace,4,{version:1,stallThreshold:4}).action,'continue');
  for (const operation of [{tool:'edit'},{tool:'read',complete:false},
    {tool:'bash',command:'ls',before:'sha256:1',after:'sha256:2',exitCode:0},
    {tool:'bash',command:'./sim 208',exitCode:0}]) {
    const changed = [{...inspect[0],...operation},...inspect.slice(1)];
    assert.equal(decide([missing,...changed],4).action,'continue');
  }
  const printed = {...missing, command:'cat build.log'};
  assert.equal(decide([printed,...inspect],4).action,'continue');
});

test('a write, unobserved action, changed workspace or in-flight request invalidates stale timing signals', () => {
  for (const [counts,steps] of [[[8,2],12],[[2,2,2],3]]) {
    const rows = counts.map((failed,i) => ({...check(i+1,failed),after:'sha256:a'}));
    const inspection = {id:'E9',tool:'read',before:'sha256:a',after:'sha256:a',complete:true,executed:true};
    const changed = [...rows,{...inspection,after:'sha256:b'}];
    const native = steps === 12 ? 'review' : 'continue';
    assert.equal(decide(changed,steps).action,native);
    assert.equal(decide([...rows,{...inspection,tool:'write'}],steps).action,native);
    assert.equal(decide([...rows,{...inspection,complete:false}],steps).action,native);
    assert.equal(reviewTimingDecision({policy:fixedReviewPolicy,rows,actionsSinceReview:steps,window:12,unresolvedAction:true}).action,native);
    assert.notEqual(decide([...rows,inspection],steps).action,native);
  }
});

function makePlanner(timingPolicy) {
  const planner = new SemanticPlanner(configuration({semanticPlannerEnabled: true, semanticRouteWindow: 4, reviewTimingPolicy: timingPolicy}));
  planner.state.routes.push({id:'D1', executions:0, reviewed_at:0, complete_observations:0,
    public_checks:0, evidence_ids_observed:[]});
  planner.select('D1', 0, {});
  planner.drain();
  return planner;
}
function step(planner, row, evidence, clock) {
  planner.dispatch({name:'bash',callId:row.callId,arguments:row.arguments});
  evidence[row.id]=row;
  planner.observe(row);
  planner.tick({state:{active:false,episode:{serial:0}}},evidence,[],clock);
}

test('blocker timing policy is pinned, and its intervention is an ordinary route review', () => {
  const early = parseReviewPolicy({version:3, stallThreshold:3, blockedReviewAfter:4});
  const late = parseReviewPolicy({...early, blockedReviewAfter:8});
  const fixed = {version:2, stallThreshold:3};
  assert.notEqual(reviewPolicyId(early), reviewPolicyId(late));
  for (const patch of [{blockedReviewAfter:3},{stallThreshold:2},{lookup:'task'}])
    assert.throws(()=>parseReviewPolicy({...early,...patch}));
  const blocked = check(4, 2);
  for (const [steps, expected] of [[3,'continue'],[4,'review'],[7,'review'],[8,'review']]) {
    assert.equal(decide([blocked],steps,early).action,expected);
    assert.equal(decide([blocked],steps,late).action,steps<8?'continue':'review');
    assert.equal(decide([blocked],steps,fixed).action,'continue');
  }
  const planner = makePlanner(early), evidence = {};
  planner.config.semanticRouteWindow = 12;
  for(let i=1;i<=3;i++) step(planner,check(i,0),evidence,i);
  step(planner,blocked,evidence,4);
  assert.equal(planner.state.pending.kind,'route_window');
  assert.deepEqual(planner.state.pending.evidence_ids,['E4']);
  const decision = planner.drain().find(event=>event.reason==='blocked_operation');
  assert.equal(decision.fixedAction,'continue');
  step(planner,check(5,0),evidence,5);
  assert.equal(planner.state.pending,null);
});

test('a single blocker cannot intervene on stale, unverified or improving feedback', () => {
  const p = {version:3, stallThreshold:3, blockedReviewAfter:4};
  const blocked = check(4,2);
  const decideHere = (rows, unresolvedAction=false) =>
    reviewTimingDecision({policy:p, rows, actionsSinceReview:6, window:12, unresolvedAction});
  for (const patch of [{complete:false},{executed:false},{exitCode:0},{exitCode:null},{timedOut:true},
    {aborted:true},{nativeToolError:true},{displayPartial:true},{jobStage:'launch'},{noMatch:true},
    {shellStageCoverage:'unknown_composite_statuses'},{pipelineNonzero:true}]) {
    assert.equal(decideHere([{...blocked,...patch}]).action,'continue');
  }
  assert.equal(decideHere([blocked],true).action,'continue');
  assert.equal(decideHere([check(3,5),blocked]).action,'continue');
  assert.equal(decideHere([blocked,{id:'E5',tool:'read'}]).action,'continue');
  assert.equal(decideHere([{...blocked,category:'search',command:'grep x y',stdout:'',noMatch:true}]).action,'continue');
  assert.equal(decideHere([{...blocked,category:'generic',command:'false',stdout:'',stderr:''}]).action,'continue');
});

test('actual scheduler resets evidence after review and preserves scheduling over checkpoint restore', () => {
  let planner = makePlanner(fixedReviewPolicy);
  const evidence = {};
  step(planner,check(1,2),evidence,1); step(planner,check(2,2),evidence,2);
  planner = new SemanticPlanner(planner.config,structuredClone(planner.state));
  step(planner,check(3,2),evidence,3);
  assert.equal(planner.state.pending.kind,'route_window');
  const log = planner.drain().find(r=>r.event==='delta_review_timing');
  assert.equal(log.reason,'repeated_failure');
  assert.equal(log.routeId,'D1');
  assert.equal(log.nativeAction,'continue');
  planner.select('D1',3,{});
  step(planner,check(4,2),evidence,4);
  assert.equal(planner.state.pending,null);
  planner.queue('failed_check_loop',['E3','E4']);
  step(planner,check(5,0),evidence,5);
  assert.equal(planner.state.pending.kind,'failed_check_loop');
});

test('absent policy follows fixed-window Delta timing on the same failure sequence', () => {
  const planner=makePlanner(null), evidence={};
  for (let i=1;i<=3;i++) step(planner,check(i,2),evidence,i);
  assert.equal(planner.state.pending,null);
  step(planner,check(4,2),evidence,4);
  assert.deepEqual(planner.state.pending,{kind:'route_window',evidence_ids:['E1','E2','E3','E4']});
});

test('fresh progress cancels a still-queued early review before the planner cooldown expires', () => {
  const planner=makePlanner(fixedReviewPolicy), evidence={};
  planner.config.semanticRouteWindow=12;
  for (let i=1;i<=3;i++) step(planner,check(i,2),evidence,i);
  assert.equal(planner.state.pending.kind,'route_window');
  step(planner,check(4,0),evidence,4);
  assert.equal(planner.state.pending,null);
});
