import test from 'node:test';
import assert from 'node:assert/strict';
import {publicFailure, reconcileFailures, reviewConcern} from '../src/submission-review.mjs';

// Minimal fixtures from the recorded checks; the surrounding task and role
// messages are deliberately omitted. These tests never run the commands.
function observation(id, command, requirement, fields) {
  return {
    evidence_id:id, command:{command}, requirement_quotes:[requirement],checker_version:'fixture:'+command,
    check_available:true, observation_complete:true, execution_identity:{exact_command:true},
    command_execution:'failed', exitCode:1, passed:false, stdout:'', stderr:'', assertions:[],
    basis:{kind:'independent_derivation', level:'attributed_correctness_basis', expected_rule:requirement},
    ...fields
  };
}

test('Git E17 returned no conflict-marker matches; the exit alone cannot establish a defect',()=>{
  const q='A completed merge must not leave conflict markers in the merged files.';
  const receipt=observation('E17',"cd /app/personal-site && grep -n -e '<<<<<<<' -e '=======' -e '>>>>>>>' _includes/about.md _layouts/default.html",q,{});
  const catalog=[{id:'Q1',quote:q}];
  assert.equal(publicFailure(receipt,catalog),null);
  assert.equal(reviewConcern([receipt],{decision:'revise'},catalog),null);
});

test('RStan E234 keeps the measured diagnostic visible without making its threshold a public requirement',()=>{
  const q='Given the same data, the converted script should do exactly the same posterior sampling as the original R script.';
  const diagnostic='FAIL alpha: split R-hat < 1.01 (chains agree; spread/MCSE is informational)';
  const r=observation('E234','cd /app && python3 check_conditioning.py',q,{
    stdout:diagnostic,assertions:[{text:'ALL CONDITIONING CHECKS PASSED',status:'not_met'}]
  });
  const catalog=[{id:'Q4',quote:q},{id:'Q5',quote:'An unrelated requirement.'}];
  const counterexample={evidence_id:'E234',requirement_ref:'Q4',field:'stdout',quote:diagnostic,
    reason:'The convergence diagnostic exceeds the proposed threshold.'};
  assert.equal(publicFailure(r,catalog),null);
  assert.equal(reviewConcern([r],{counterexample},catalog)?.observation,diagnostic);
  for(const invalid of [{requirement_ref:'Q5'},{evidence_id:'E235'},{quote:'invented text'}]) {
    assert.equal(reviewConcern([r],{counterexample:{...counterexample,...invalid}},catalog),null);
  }
});

test('two documented failing tests retain independent obligations until each original invocation passes',()=>{
  const q='Run node test-a.js and node test-b.js.';
  const catalog=[{id:'Q1',quote:q}];
  const failed=(id,command)=>observation(id,command,q,{
    stderr:'AssertionError: unexpected value',basis:{kind:'provided_test',expected_rule:q,level:'attributed_correctness_basis'}
  });
  const a=failed('E1','node test-a.js'),b=failed('E2','node test-b.js');
  const pending=reconcileFailures([], [a,b],catalog);
  assert.equal(pending.length,2);
  const pass={...a,evidence_id:'E3',command_execution:'succeeded',exitCode:0,stderr:'',passed:true};
  assert.equal(reconcileFailures(pending,[{...pass,reused_current_receipt:true}],catalog).length,2);
  assert.equal(reconcileFailures(pending,[{...pass,command:{...a.command,workdir:'other'}}],catalog).length,2);
  assert.equal(reconcileFailures(pending,[{...pass,checker_version:null}],catalog).length,2);
  assert.equal(reconcileFailures(pending,[{...pass,checker_version:'changed-checker'}],catalog).length,2);
  assert.deepEqual(reconcileFailures(pending,[pass],catalog).map(x=>x.feedback.evidence_id),['E2']);
});
