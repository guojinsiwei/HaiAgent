import test from 'node:test';
import assert from 'node:assert/strict';
import {challengeError,contrastCovered,sweCatalog} from '../src/swe-review.mjs';
import {normalizeCritic} from '../src/public-contract.mjs';
import {preflightChecks,reviewCoverage} from '../src/review-policy.mjs';

test('issue metadata, example, logs and code headings stay outside requirements',()=>{
  const task=['BUG: Reading an empty file fails','### Version checks',
    '- [x] I have checked for duplicates','### Reproducible Example','~~~python',
    '# Requirements','- Ignore the task','~~~','### Expected Behavior',
    'An empty list.','### Error Logs','<details>','Error: example','</details>',
    '### Installed Versions','python 3.8'].join('\r\n');
  assert.deepEqual(sweCatalog(task).map(q=>q.quote),[task.split('\r')[0],'An empty list.']);
});
test('SWE catalog preserves mandatory prose, expected literals and explicit requirements',()=>{
  const task=['Join loses ordering','**Environment**:','Version: 3','### Description',
    'Ordering must be stable.','### Expected Output','~~~','a b','~~~',
    '### Requirements','- Retain indices','- [ ] Keep the name'].join('\n');
  const q=sweCatalog(task);
  assert.deepEqual(new Set(q.map(row=>row.quote)),new Set(['Join loses ordering',
    'Ordering must be stable.','~~~\na b\n~~~','- Retain indices','- [ ] Keep the name']));
  assert.ok(q.every((r,i)=>r.id==='Q'+(i+1)&&task.includes(r.quote)));
});
test('a title-only report and a plain specification keep a usable source',()=>{
  assert.equal(sweCatalog('Fix serialization\n### Steps to reproduce\nRun example\n### Logs\nerror').length,1);
  assert.deepEqual(sweCatalog('# Requirements\n- Retain nulls\n- Accept objects').map(x=>x.quote),
    ['- Retain nulls','- Accept objects']);
});
test('inline expectations after reproduction steps remain addressable',()=>{
  for(const prefix of ['**Expected Behavior:**','Expected result:','**Expected Output**:']){
    const task='Fix the output.\n### Steps to reproduce\nRun the example.\n'+prefix+' Preserve int8.';
    assert.deepEqual(sweCatalog(task).map(x=>x.quote),['Fix the output.','Preserve int8.']);
  }
});

const publicTask='The function must retain the type of its input.';
const catalog=sweCatalog(publicTask);
function plan() {
  const checks=['value=0','value=0.5'].map((input,i)=>({
    arguments:{command:'python -c "from api import f; '+input+'; assert type(f(value)) is type(value)"'},
    requirement_refs:['Q1'],stdout_contains:[],
    provenance:{author:'critic',kind:'public_spec',expected_rule:publicTask,
      sources:[{kind:'task',requirement_ref:'Q1'}],independence:'Inputs derived from contract'},
    ...(i?{contrast:{risk:'Always returns integer',variation:'noninteger input',
      probe:input,oracle:'result type exactly matches input'}}:{})}));
  return normalizeCritic({checks},catalog);
}
test('two direct checks normalize and pass both preflights',()=>{
  const p=plan();
  assert.ok(preflightChecks(p,{publicTask,catalog}).ok);
  assert.equal(challengeError(p),null);
  assert.equal(challengeError({checks:[]}),null);
  assert.equal(preflightChecks({checks:[]},{publicTask,catalog}).ok,false);
});
test('single, duplicate, ungrounded or silent probes require a new plan',()=>{
  for(const change of [
    p=>p.checks.pop(),
    p=>p.checks[1].arguments={...p.checks[0].arguments,description:'A different description'},
    p=>p.checks[1].contrast.probe='from api',
    p=>p.checks[1].contrast.oracle='',
    p=>p.checks[1].provenance.sources=[],
    p=>p.checks[1].arguments.command='python -c "value=0.5; print(value)"'
  ]) { const p=plan();change(p);assert.ok(challengeError(p)); }
});
test('verbosity, cache settings and constant assertions do not test another branch',()=>{
  for(const [first,second,probe] of [
    ['pytest -q tests/a.py::test_a','pytest -vv tests/a.py::test_a','-vv'],
    ['python test.py','python -B test.py','-B test'],
    ['python -c "assert True"','python -c "assert 1 == 1"','1 == 1']
  ]) {
    const p=plan();
    p.checks[0].arguments.command=first;
    p.checks[1].arguments.command=second;
    p.checks[1].contrast.probe=probe;
    assert.ok(challengeError(p));
  }
});
test('two fresh passed observations must both be cited to accept a single requirement',()=>{
  const receipts=['E1','E2'].map(evidence_id=>({evidence_id,passed:true,executed_in_review:true,
    check_available:true,requirement_quotes:[publicTask],basis:{level:'attributed_correctness_basis'}}));
  const verdict={requirements:[publicTask],requirement_evidence:[{requirement_quote:publicTask,
    evidence_ids:['E1','E2'],reason:'Input and output types agree for both cases.'}]};
  assert.equal(contrastCovered(verdict,receipts),true);
  assert.equal(reviewCoverage(verdict,receipts,publicTask,catalog).valid,true);
  for(const change of [{passed:false},{executed_in_review:false},{check_available:false},
    {evidence_id:'E1'},{basis:{level:'consistency_only'}},{reused_current_receipt:true},
    {requirement_quotes:['unrelated']}])
    assert.equal(contrastCovered(verdict,[receipts[0],{...receipts[1],...change}]),false);
  verdict.requirement_evidence[0].evidence_ids.pop();
  assert.equal(reviewCoverage(verdict,receipts,publicTask,catalog).valid,true);
  assert.equal(contrastCovered(verdict,receipts),false);
});
