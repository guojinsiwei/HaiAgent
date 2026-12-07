import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {checkerUnavailable, reviewFeedback, submissionIdentity} from '../src/submission-review.mjs';
import {deliveryPaths} from '../src/progress.mjs';

const traces = JSON.parse(readFileSync(new URL('./critic-review-receipts.json',import.meta.url),'utf8').replace(/^\uFEFF/,''));
const distribution = traces.find(r=>r.task==='distribution-search');
const receipts = distribution.receipts.map(r=>({...r,check_available:!checkerUnavailable(r,distribution.public_task)}));

test('a missing Critic-created script cannot turn a successful deliverable run into a failed check',()=>{
  const missing=receipts.find(r=>!r.check_available);
  assert.ok(missing.stderr.includes("can't open file"));
  assert.ok(receipts.some(r=>r.check_available && r.passed));
  assert.equal(reviewFeedback(receipts,{},[]),null);
  assert.equal(checkerUnavailable(missing,'Deliver the script verify_dist.py'),false);
});

test('a new grounded contradiction steers even if the check printed a wrong answer with exit zero',()=>{
  const row={evidence_id:'E2',check_available:true,passed:true,stdout:'Observed rows: 5',stderr:''};
  const claim={evidence_id:'E2',requirement_ref:'Q1',field:'stdout',quote:'rows: 5',reason:'The task requires 11 rows.'};
  assert.equal(reviewFeedback([row],{counterexample:claim},[{id:'Q1'}]).kind,'observed_discrepancy');
  assert.equal(reviewFeedback([row],{counterexample:{...claim,quote:'rows: 2'}},[{id:'Q1'}]),null);
  assert.equal(reviewFeedback([row],{counterexample:{...claim,requirement_ref:'Q8'}},[{id:'Q1'}]),null);
  const fail=traces.filter(r=>r.task==='prove-plus-comm').flatMap(r=>r.receipts)
    .find(r=>!r.passed && !checkerUnavailable(r, ''));
  assert.equal(reviewFeedback([{...fail,check_available:true}],{},[]).kind,'failed_public_check');
});

test('material output and changed check result reopen review, unrelated scratch revisions do not',()=>{
  assert.ok(deliveryPaths(distribution.public_task,'/app').includes('dist.npy'));
  const s={taskGoal:distribution.public_task,scope:'sha256:workspace',dependencies:{'dist.npy':'file:A'},delivery:{requested_artifacts:['dist.npy']}};
  const initial=submissionIdentity(s,['verify'],null);
  s.scope='sha256:new-scratch'; s.dependencies['unasked-check.py']='file:B';
  assert.equal(submissionIdentity(s,['verify'],null),initial);
  s.dependencies['dist.npy']='missing';
  assert.notEqual(submissionIdentity(s,['verify'],null),initial);
  s.dependencies['dist.npy']='file:A';
  s.evidence={E5:{command:'verify',executed:true,complete:true,exitCode:0,stdout:'changed result'}};
  assert.notEqual(submissionIdentity(s,['verify'],null),initial);
});
