import test from 'node:test';
import assert from 'node:assert/strict';
import {assessBehaviorCoverage,BEHAVIOR_COVERAGE_REQUIREMENTS} from '../lib/behavior-coverage.mjs';
const baseline={id:'a',workflow:{hook:'agent_main',entry:'start'}},candidate={id:'b',workflow:{hook:'agent_main',entry:'changed'}};
const cases=()=>Array.from({length:5},(_,i)=>({frozen_input_sha256:String(i).repeat(64),source_identity:`task-${i}/F0`,kind:i?'normal':'failure',
  baseline_operations:[{role:'planner'}],candidate_operations:[{role:i?'planner':'monitor'}]}));
const assess=rows=>assessBehaviorCoverage({baseline,candidate,cases:rows,runtime_sha256:'f'.repeat(64)});
test('changed-prefix fraction is diagnostic evidence',()=>{
  const result=assess(cases());assert.equal(result.eligible,true);assert.equal(result.change_ratio,.2);
});
test('two changed prefixes among five remain eligible for evaluation',()=>{
  const rows=cases();rows[1].candidate_operations=[{role:'converter'}];
  assert.equal(assess(rows).eligible,true);assert.equal(assess(rows).change_ratio,.4);
});
test('two distinct normal and failure prefixes suffice even when both change',()=>{
  const rows=cases().slice(0,2).map(x=>({...x,candidate_operations:[{role:'converter'}]}));
  const result=assess(rows);assert.equal(result.eligible,true);assert.equal(result.distinct_cases,2);assert.equal(result.change_ratio,1);
});
test('duplicate frozen states or source identities cannot establish independent coverage',()=>{
  const rows=cases();rows.push({...rows[4]});assert.ok(assess(rows).reasons.includes('duplicate_frozen_behavior_input'));
  rows[5].frozen_input_sha256='e'.repeat(64);assert.ok(assess(rows).reasons.includes('duplicate_frozen_behavior_input'));
});
test('one source or missing normal/failure control cannot establish coverage',()=>{
  assert.equal(assess(cases().slice(0,1)).eligible,false);
  assert.equal(assess(cases().map(x=>({...x,kind:'normal'}))).eligible,false);
  assert.equal(assess(cases().map(x=>({...x,kind:'failure'}))).eligible,false);
});
test('unchanged main graph still requires independent evidence while legacy versions retain existing evaluation',()=>{
  assert.equal(assessBehaviorCoverage({baseline,candidate:{...baseline,id:'c'},cases:[]}).eligible,false);
  assert.equal(assessBehaviorCoverage({baseline:{id:'a'},candidate:{id:'b'},cases:[]}).applicable,false);
});
test('coverage requirements cannot be changed by a caller and have no drift threshold',()=>{
  assert.deepEqual(BEHAVIOR_COVERAGE_REQUIREMENTS,{min_distinct_cases:2});
  assert.throws(()=>{BEHAVIOR_COVERAGE_REQUIREMENTS.min_distinct_cases=1;},TypeError);
});
