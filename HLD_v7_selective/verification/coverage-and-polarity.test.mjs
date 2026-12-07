import test from 'node:test';
import assert from 'node:assert/strict';
import {requirementCatalog} from '../src/public-contract.mjs';
import {coverageValid} from '../src/review-policy.mjs';
import {publicFailure,submissionPaths} from '../src/submission-review.mjs';

test('every catalogued requirement needs its own mapped evidence',()=>{
  for (const task of ['# Requirements\n- Save 42.\n- End with a newline.','Save 42. End with a newline.']) {
    const catalog=requirementCatalog(task,{includeProse:true}),quotes=catalog.map(q=>q.quote);
    assert.equal(quotes.length,2);
    const receipts=quotes.map((q,i)=>({passed:true,evidence_id:'E'+(i+1),requirement_quotes:[q],basis:{level:'attributed_correctness_basis'}}));
    const mappings=quotes.map((q,i)=>({requirement_quote:q,reason:'direct assertion',evidence_ids:[receipts[i].evidence_id]}));
    assert.equal(coverageValid({requirements:quotes,requirement_evidence:mappings},receipts,task),true);
    assert.equal(coverageValid({requirements:quotes.slice(0,1),requirement_evidence:mappings},receipts,task),false);
    assert.equal(coverageValid({requirements:quotes,requirement_evidence:mappings.slice(0,1)},receipts,task),false);
  }
});

test('a presence assertion for a forbidden word cannot create a sticky failure or validate the prohibition',()=>{
  const task='Do not include DEBUG in the output.';
  const catalog=requirementCatalog(task,{includeProse:true});
  const receipt={check_available:true,evidence_id:'E1',observation_complete:true,execution_identity:{exact_command:true},
    command_execution:'succeeded',command:{command:'node check.cjs'},requirement_quotes:[task],stdout:'normal',stderr:'',
    basis:{kind:'public_spec',level:'attributed_correctness_basis',expected_rule:task},assertions:[{text:'DEBUG',status:'not_met'}],passed:false};
  assert.equal(publicFailure(receipt,catalog),null);
  const verdict={requirements:[task],requirement_evidence:[{requirement_quote:task,reason:'marker printed',evidence_ids:['E1']}]};
  assert.equal(coverageValid(verdict,[{...receipt,stdout:'DEBUG',passed:true,assertions:[{text:'DEBUG',status:'met'}]}],task),false);
  assert.equal(coverageValid(verdict,[{...receipt,stdout:'',passed:true,assertions:[]}],task),true);
});

test('headings, narrative and fenced examples stay in public context without creating independent test obligations',()=>{
  const task=['# Background','A byte stream is a sequence of bytes.','','## Requirements','- Save 42.','- End with a newline.',
    '','## Usage examples','Run the following demonstration.','```md','# Requirements','- Print an example.','```'].join('\n');
  assert.deepEqual(requirementCatalog(task,{includeProse:true}).map(r=>[r.id,r.quote]),[['Q1','- Save 42.'],['Q2','- End with a newline.']]);
});

test('affirmative and prohibited outputs on the same line keep their own scope',()=>{
  assert.deepEqual(submissionPaths('Save result.txt. Do not create scratch.txt.'),['result.txt']);
  assert.deepEqual(submissionPaths('Never generate scratch.txt; write result.txt.'),['result.txt']);
  assert.deepEqual(submissionPaths('Save result.txt without creating scratch.txt.'),['result.txt']);
  assert.deepEqual(submissionPaths('Deliverables:\n- result.txt\n- scratch.txt must not be created.'),['result.txt']);
  assert.deepEqual(submissionPaths('Required outputs:\n- result.txt\nDo not create these files:\n- scratch.txt'),['result.txt']);
  const instructions=['# Required outputs','- result.txt','## Example','Create demo.txt.','### Example details','Save temporary.txt.',
    '# Notes','```sh','create sample.txt','```','# Deliverables','- final.json'].join('\n');
  assert.deepEqual(submissionPaths(instructions),['result.txt','final.json']);
});

test('the requested literal JSON belongs to one public requirement and cannot request extra files',()=>{
  const requirement=['Write exactly the following JSON to result.json:','','```json','{"message":"Create trap.txt."}','```'].join('\r\n');
  const task=requirement+'\r\n\r\n# Examples\r\nWrite exactly the following JSON to demo.json:\r\n```json\r\n{}\r\n```';
  assert.deepEqual(requirementCatalog(task,{includeProse:true}).map(q=>q.quote),[requirement]);
  assert.deepEqual(submissionPaths(task),['result.json']);
});

test('a fenced list of required output paths retains extensionless files and cannot execute sample commands',()=>{
  const list=['# Required outputs','```text','- bin/solver','metrics.json','```'].join('\n');
  const task=list+'\n\n# Examples\n```sh\ntouch demo.txt\n```';
  assert.deepEqual(requirementCatalog(task,{includeProse:true}).map(q=>q.quote),[list]);
  assert.deepEqual(submissionPaths(task),['bin/solver','metrics.json']);
  assert.deepEqual(submissionPaths('Required outputs:\n```sh\ntouch demo.txt\n```'),[]);
});
