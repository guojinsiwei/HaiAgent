import assert from 'node:assert/strict';
import test from 'node:test';
import {interpretationReview,submissionPaths} from '../src/submission-review.mjs';

const quote='Report the annual total.';
const catalog=[{id:'Q1',quote}];
const gap={id:'G1',status:'open',obligation_id:'gross_net',proof_obligation:'correctness_basis',requirement_quote:quote,detail:'Which total does the task request?'};
const update={gap_id:'G1',status:'open',evidence_ids:['E4'],reason:'Gross: 160 and net: 120 are distinct interpretations.'};
const receipt={evidence_id:'E4',check_available:true,passed:true,observation_complete:true,command_execution:'succeeded',
  execution_identity:{exact_command:true},gap_ids:['G1'],requirement_quotes:[quote],command:{command:'node verify.cjs'},
  basis:{kind:'independent_derivation',level:'attributed_correctness_basis',sources:[{kind:'task',quote}]},
  checker_version:'hash1',exitCode:0,stdout:'gross: 160\nnet: 120\nadjusted: 140\n',stderr:'',assertions:[]};
const review=({u=update,g=[gap],r=[receipt],q=catalog,d='output hash'}={})=>interpretationReview([u],g,r,q,d);

test('an open correctness obligation can relay concrete labeled options and a third value omitted by the Critic',()=>{
  assert.deepEqual(review().choices[0].observed_choices,['gross: 160','net: 120','adjusted: 140']);
  for(const mutation of [
    {g:[{...gap,proof_obligation:'behavior'}]},{u:{...update,status:'closed'}},{q:[]},
    {r:[{...receipt,check_available:false}]},{r:[{...receipt,observation_complete:false}]},
    {r:[{...receipt,reused_current_receipt:true}]},{r:[{...receipt,requirement_quotes:['other']}]},
    {u:{...update,evidence_ids:['E9']}},{r:[{...receipt,gap_ids:['G2']}]},
    {u:{...update,reason:'Gross: 160; net: 120; calculation reproduced.'}},
    {u:{...update,reason:'Ambiguous other fields: errors=160 and successes=120.'}},
    {u:{...update,reason:'Which number is intended? gross: 1601 and net: 1202.'}},
    {r:[{...receipt,stdout:'gross: 120\nnet: 120'}]}
  ])assert.equal(review(mutation),null);
});

test('a replay key binds the deliverable, every obligation, executable, observation and public source',()=>{
  const identity=review().identity;
  assert.ok(identity);
  const repeated={...receipt,evidence_id:'E9',command:{...receipt.command,description:'new metadata'},
    basis:{...receipt.basis,expected_rule:'paraphrase'}};
  assert.equal(review({u:{...update,reason:'The scope choice is gross=160 or net=120.',evidence_ids:['E9']},r:[repeated]}).identity,identity);
  for(const mutation of [
    {g:[{...gap,status:'needs_reverification'}]},{g:[{...gap,detail:'Another predicate'}]},
    {r:[{...receipt,command:{command:'node different.cjs'}}]},{r:[{...receipt,checker_version:'new hash'}]},
    {r:[{...receipt,stdout:receipt.stdout+'source changed'}]},
    {r:[{...receipt,basis:{...receipt.basis,sources:[{kind:'evidence',evidence_id:'E3'}]}}]},
    {d:'changed output'}
  ])assert.notEqual(review(mutation).identity,identity);
  for(const mutation of [{g:[gap,{...gap,id:'G2'}]},{d:null},{r:[receipt,{...receipt,passed:false}]},
    {r:[{...receipt,basis:{level:'behavior_only'}}]}])assert.equal(review(mutation).identity,null);
});

test('a format restriction before an explicit file destination preserves the deliverable and any actual prohibitions',()=>{
  assert.deepEqual(submissionPaths('Write the value without spaces or commas (e.g. "1000000") to the file /app/out.txt.'),['out.txt']);
  assert.deepEqual(submissionPaths('Save the name without quotes to the file result.txt, but do not create scratch.txt.'),['result.txt']);
  assert.deepEqual(submissionPaths('Do not write the number without commas to the file forbidden.txt.'),[]);
  assert.deepEqual(submissionPaths('Write a summary to report.txt without writing anything to the file secret.txt.'),['report.txt']);
});
