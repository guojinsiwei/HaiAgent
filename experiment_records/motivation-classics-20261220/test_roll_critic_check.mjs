import test from 'node:test';
import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {check} from './roll_critic_check.mjs';
import {CRITIC_V4} from './frozen/public-contract.mjs';

const cli = input => {
  const r = spawnSync(process.execPath,[fileURLToPath(new URL('roll_critic_check.mjs',import.meta.url))],
    {input, encoding:'utf8',timeout:10000});
  assert.ifError(r.error);
  assert.equal(r.status,0,r.stderr);
  assert.equal(r.stderr,'');
  return JSON.parse(r.stdout);
};
const catalog = [{id:'Q1',quote:'Preserve Unicode labels during a deep copy.'}];
const gap = {requirement_ref:'Q1',detail:'Verify a Unicode label'};
const command = {arguments:{command:'python -m pytest tests/test_copy_unicode.py'},requirement_refs:['Q1']};
const plan = {decision:'revise',new_gaps:[gap],checks:[command]};
const validate = obj => check({text:JSON.stringify(obj),catalog});

test('stdin fixture captures a long real review request with only synthetic receipts', () => {
  const r = cli('{"fixture":true}');
  assert.deepEqual(Object.keys(r),['system','payload']);
  assert.equal(r.system,CRITIC_V4);
  assert.equal(r.payload.stage,'plan_checks');
  assert.equal(Object.keys(r.payload.evidence).length,16);
  assert.equal(r.payload.requirement_catalog[0].quote,catalog[0].quote);
  assert.match(r.payload.working_diff,/index.copy/);
  assert.ok(JSON.stringify(r).length > 40000 && JSON.stringify(r).length < 54000);
});

test('frozen parser handles fences, keeps decisions and emits no commands or quoted source', () => {
  const fence = String.fromCharCode(96).repeat(3);
  const text = fence + 'json\n' + JSON.stringify(plan) + '\n' + fence;
  assert.deepEqual(cli(JSON.stringify({text,catalog})),{ok:true,decision:'revise',checks:1,gaps:1});
  assert.deepEqual(validate({...plan,decision:'accept',new_gaps:[]}),{ok:true,decision:'accept',checks:1,gaps:0});
  assert.deepEqual(validate({...plan,checks:[]}),{ok:true,decision:'revise',checks:0,gaps:1});
});

test('no repair of malformed JSON, incorrect references or missing actions', () => {
  for (const obj of [{},[],{decision:'revise'},{...plan,decision:'approve'},
    {...plan,checks:[] ,decision:'accept'},{...plan,checks:[{}]},
    {...plan,checks:[command,command,command]},{...plan,new_gaps:null},
    {...plan,new_gaps:[{}]},{...plan,new_gaps:[{...gap,requirement_ref:'Q34'}]},
    {...plan,checks:[{...command,requirement_refs:['Q2']}]},
    {...plan,new_gaps:[{...gap,requirement_quote:'Conflict'}]}]) {
    const r = validate(obj);
    assert.equal(r.ok,false);
    assert.ok(r.error && r.error.length < 100);
  }
  for (const text of ['','{"decision":"revise","checks":[{"secret":"private"}},', JSON.stringify(plan)+' {}']) {
    const r = check({text,catalog});
    assert.equal(r.ok,false);
    assert.doesNotMatch(r.error,/secret|private/);
  }
  assert.equal(cli('invalid input').ok,false);
});
