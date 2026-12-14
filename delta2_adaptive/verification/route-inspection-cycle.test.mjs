import assert from 'node:assert/strict';
import test from 'node:test';
import {inspectionCycle} from '../src/route-inspection-cycle.mjs';
import {reviewTimingDecision} from '../src/review-timing.mjs';

const route={id:'D1',progress_signal:'A public comparison shows a measured speedup on the same dataset.'};
function pages(keys) {
  return Array.from(keys,(key,i)=>({id:'E'+(i+1),key,tool:'read',stdout:'page '+key,stderr:'',
    before:'sha256:one',after:'sha256:one',executed:true,complete:true,executionStatus:'native_tool_returned'}));
}

test('a pending measurement and repeated identical returned pages bring forward an ordinary review',()=>{
  const rows=pages('ABABA');
  assert.deepEqual(inspectionCycle(route,rows,3),{evidenceIds:['E1','E2','E3','E4','E5'],redundant:3,distinctRepeatedActions:2});
  const decide=(version,stallThreshold,unresolvedAction=false)=>reviewTimingDecision({
    policy:{version,stallThreshold},route,rows,window:12,actionsSinceReview:rows.length,unresolvedAction});
  assert.equal(decide(2,3).reason,'route_measurement_pending');
  assert.equal(decide(2,5).action,'continue');
  assert.equal(decide(1,3).action,'continue');
  assert.equal(decide(2,3,true).action,'continue');
});

test('fresh information, inactive measurements, uncertain receipts and changes of scope break the cycle',()=>{
  assert.equal(inspectionCycle({progress_signal:'Identify the relevant entry point in the source.'},pages('ABABA'),3),null);
  for (const keys of ['ABCDE','ABABC','AAAAA']) assert.equal(inspectionCycle(route,pages(keys),3),null);
  for (const change of [{after:'sha256:two'},{after:undefined},{complete:false},{displayPartial:true},
    {executed:false},{nativeToolError:true},{stdout:'new contents'},{tool:'write'}]) {
    const rows=pages('ABABA');
    Object.assign(rows.at(-1),change);
    assert.equal(inspectionCycle(route,rows,3),null);
  }
  const newEnvironment=pages('ABABABAB');
  for (const row of newEnvironment.slice(4)) row.before=row.after='sha256:two';
  assert.equal(inspectionCycle(route,newEnvironment,3),null);
});

test('Monitor-free timing recognizes a cross-page loop even with an unseen route description',()=>{
  const route={id:'D1',progress_signal:'确认输出接口满足消费方约定'};
  const rows=pages('CABABA');
  const decide=(policy,rows,steps=rows.length,unresolvedAction=false)=>reviewTimingDecision({
    policy,route,rows,window:12,actionsSinceReview:steps,unresolvedAction});
  const early={version:3,stallThreshold:3,blockedReviewAfter:4},late={...early,blockedReviewAfter:8};
  const result=decide(early,rows);
  assert.equal(result.reason,'repeated_route_reads');
  assert.equal(result.fixedAction,'continue');
  assert.equal(decide(late,rows).action,'continue');
  assert.equal(decide(late,pages('CABABABA')).action,'review');
  assert.equal(decide({version:2,stallThreshold:3},rows).action,'continue');
  for(const keys of ['CABCDE','CABABD','CAAAAA']) assert.equal(decide(early,pages(keys)).action,'continue');
  for(const change of [{tool:'write'},{tool:'bash'},{complete:false},{displayPartial:true},{after:'sha256:other'}])
    assert.equal(decide(early,[{...rows[0],...change},...rows.slice(1)]).action,'continue');
  assert.equal(decide(early,rows,7).action,'continue');
  assert.equal(decide(early,rows,6,true).action,'continue');
});
