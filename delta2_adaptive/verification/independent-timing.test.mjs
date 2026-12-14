import test from 'node:test';
import assert from 'node:assert/strict';
import {parseReviewPolicy, reviewTimingDecision, reviewPolicyId} from '../src/review-timing.mjs';
import {independentPolicies as arms} from '../evolution/fork-selection.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';

const decide=(policy,rows,other={})=>reviewTimingDecision({policy,rows,actionsSinceReview:rows.length,
  route:{id:'D1',progress_signal:'定位入口'},window:12,...other});
const receipt=i=>({id:'E'+i,callId:'call'+i,executed:true,complete:true,stderr:'',
  before:'sha256:one',after:'sha256:one'});
const pages=keys=>Array.from(keys,(key,i)=>({...receipt(i+1),key,tool:'read',stdout:key,executionStatus:'native_tool_returned'}));
const check=(i,patch={})=>({...receipt(i),tool:'bash',category:'test',key:'suite',command:'pytest -q tests',
  exitCode:1,stdout:'FAILED tests/example.py::test_one - AssertionError\n1 failed, 7 passed in '+i+'.12s',...patch});

test('separate policies reject mixed behaviors, arbitrary task data and unsupported thresholds',()=>{
  assert.equal(new Set(Object.values(arms).map(reviewPolicyId)).size,4);
  for (const patch of [{failedChecks:2},{readRepeats:0},{readRepeats:4},{readRepeats:true},{stallThreshold:2},{task:'remember'}])
    assert.throws(()=>parseReviewPolicy({...arms.read2,...patch}));
});

test('the read candidates target a redundant suffix and ask for review only on the current route',()=>{
  const rows=[{...receipt(0),tool:'write',before:'sha256:old'},...pages('ABAB')];
  const result=decide(arms.read2,rows);
  assert.deepEqual([result.action,result.fixedAction,result.reason],['review','continue','repeated_route_reads']);
  assert.deepEqual(result.evidenceIds,['E1','E2','E3','E4']);
  assert.equal(decide(arms.read3,rows).action,'continue');
  assert.equal(decide(arms.read3,pages('ABABA')).action,'review');
  assert.equal(decide(arms.check2,rows).action,'continue');
  for (const patch of [{callId:'call1'},{id:'E1'},{displayPartial:true},{aborted:true},{timedOut:true},
    {before:'sha256:prev'},{key:'C'},{stdout:'fresh'}])
    assert.equal(decide(arms.read2,[...rows.slice(0,-1),{...rows.at(-1),...patch}]).action,'continue');
  for (const patch of [{actionsSinceReview:6},{unresolvedAction:true}])
    assert.equal(decide(arms.read2,rows,patch).action,'continue');
  assert.equal(decide(arms.read2,rows,{window:5}).reason,'native_window');
});

test('missing utilities never trigger the new review, including after four completed actions',()=>{
  for (const exe of ['ps','pgrep','unseen']) {
    const rows=[...pages('ABC'),check(4,{category:'generic',command:exe,exitCode:127,
      stdout:'',stderr:exe+': command not found'})];
    assert.equal(decide({version:3,stallThreshold:3,blockedReviewAfter:4},rows).reason,'blocked_operation');
    for (const policy of Object.values(arms)) assert.equal(decide(policy,rows).action,'continue');
  }
});

test('two actual comparable checks must fail identically, without progress or editing in between',()=>{
  const rows=[check(0),...pages('A'),check(2)];
  const result=decide(arms.check2,rows);
  assert.equal(result.reason,'repeated_failed_check');
  assert.deepEqual(result.evidenceIds,['E0','E2']);
  assert.equal(result.fixedAction,'continue');
  assert.equal(decide(arms.read2,rows).action,'continue');
  for (const patch of [{key:'other'},{exitCode:127},{exitCode:0},{jobStage:'final'},{tool:'read'},
    {before:'sha256:other'},{displayPartial:true},{pipelineNonzero:true},{complete:false},{noMatch:true},
    {command:'pytest -x tests'},{command:'pytest tests || false'},{stdout:'1 failed, 7 passed in 1.12s'},
    {stdout:check(1).stdout.replace('test_one','test_two')},{stdout:check(1).stdout.replace('7 passed','8 passed')}])
    assert.equal(decide(arms.check2,[check(0),check(1,patch)]).action,'continue');
  assert.equal(decide(arms.check2,[check(0),{...rows[1],tool:'write'},check(2)]).action,'continue');
  const publicGoal=(i,scope)=>check(i,{command:'npm test',stdout:'assertion failed',reviewChecks:[{scope,passed:false}]});
  assert.equal(decide(arms.check2,[publicGoal(1,'a'),publicGoal(2,'a')]).action,'review');
  assert.equal(decide(arms.check2,[publicGoal(1,'a'),publicGoal(2,'b')]).action,'continue');
});

test('a pending extra review is withdrawn on fresh progress without stopping or switching the route',()=>{
  const p=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticRouteWindow:12,
    monitorEnabled:false,reviewTimingPolicy:arms.check2});
  p.state.routes.push({id:'D1',executions:0,reviewed_at:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
  p.select('D1',0,{});
  const evidence={};
  function step(row) {
    p.dispatch({name:'bash',callId:row.callId,arguments:{command:row.command}});
    evidence[row.id]=row;
    p.observe(row);
    p.tick({state:{active:false,episode:{serial:0}}},evidence,[],p.active().executions);
  }
  step(check(1)); step(check(2));
  assert.equal(p.state.pending.kind,'route_window');
  assert.deepEqual(p.state.pending.evidence_ids,['E1','E2']);
  step(check(3,{stdout:'8 passed in 1.08s',exitCode:0}));
  assert.equal(p.state.pending,null);
  assert.equal(p.state.active,'D1');
});
