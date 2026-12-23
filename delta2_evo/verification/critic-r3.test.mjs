import test from 'node:test';
import assert from 'node:assert/strict';
import {advance} from '../evolution/loop.mjs';
import {schedule} from '../evolution/study.mjs';
import pilot from '../datasets/pilot.json' with {type:'json'};
import {verificationReceipt} from '../src/verification-receipt.mjs';
import {reviewConcern} from '../src/submission-review.mjs';

test('round one stops after paired candidates and never reads round two or validation',()=>{
  const seen=[];
  const output=advance(schedule(pilot),j=>{
    assert.equal(j.round,0);seen.push(j.id);
    return {ok:true,task:j.task,arm:j.arm,experiment:j.experiment,baseConfig:'v2',modelId:'model',
      environment:j.task,leases:[j.id],requests:1,states:['initial','blocked'],
      score:1,tokens:12,applied:Object.keys(j.policy.rules)};
  },{firstRoundOnly:true});
  assert.equal(output.status,'round_complete');
  assert.equal(new Set(seen).size,36);
  assert.equal(output.history.length,1);
  assert.equal(output.jobs,undefined);
});
test('counterexample feedback is bound to a current executed check and a real quoted observation',()=>{
  const args={command:'node review-client.mjs payload',workdir:'/testbed'};
  const quote='Returns an empty sequence on empty input.';
  const check={arguments:{command:'python probe.py'},requirement_quotes:[quote]};
  const row={command:args.command,arguments:args,id:'E8',callId:'kz-critic-check-1',executed:true,
    complete:true,exitCode:1,stdout:'',stderr:'AssertionError: got None'};
  const receipt=verificationReceipt(check,row,row,null,{executedArguments:args});
  receipt.check_available=true;
  const claim={evidence_id:'E8',requirement_ref:'Q1',field:'stderr',quote:'got None',reason:'Not a sequence'};
  const checkClaim=claim=>reviewConcern([receipt],{counterexample:claim},[{id:'Q1',quote}]);
  assert.equal(checkClaim(claim).kind,'observed_discrepancy');
  assert.equal(checkClaim({...claim,quote:'made up'}),null);
  receipt.check_available=false;
  assert.equal(checkClaim(claim),null);
});
