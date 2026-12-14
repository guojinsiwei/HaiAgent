import test from 'node:test';
import assert from 'node:assert/strict';
import {anchors, labeledSteps} from './demand.mjs';

test('both sides use identical, case-sensitive lexical anchors', () => {
  const text = 'open /tmp/Unique.log, then score 0.9772; bar::foo or parseFrame and read_count in "b.tsv"';
  assert.deepEqual(anchors(text), new Set(['/tmp/Unique.log', '0.9772', 'bar::foo', 'parseFrame', 'read_count', 'b.tsv']));
  assert.equal(anchors(text).has('/tmp/unique.log'), false);
});

test('generic protocol/cmd/path words, ordinary counts and flags provide no signal', () => {
  assert.equal(anchors('exit_code tool_call rawRef 127 0.000 true cat | /usr/bin/bash > /dev/null ' +
    '/app/README.md kz_update recuris_verify E123 --write_result').size, 0);
});

test('attributes new anchors to a unique receipt, including stderr; excludes known and ambiguous anchors', () => {
  const steps = [
    {inputText:'cat /tmp/known.tsv', receipts:[
      {id:'E1', stdout:'a_seen b_seen /tmp/known.tsv /tmp/next.npy /tmp/shared.tsv'},
      {id:'E2', stderr:'Got /tmp/shared.tsv and /tmp/fail.xml'}],
     nextText:'open /tmp/shared.tsv /tmp/known.tsv /tmp/next.npy /tmp/fail.xml'},
    {inputText:'open /tmp/shared.tsv /tmp/known.tsv /tmp/next.npy /tmp/fail.xml', receipts:[
      {id:'E3', stdout:'a_seen /tmp/next.npy /tmp/shared.tsv /tmp/fresh.xml'}],
     nextText:'cat a_seen /tmp/next.npy /tmp/shared.tsv /tmp/fresh.xml'},
  ];
  const [first, second] = labeledSteps(steps);
  assert.deepEqual(first, new Map([['E1', new Set(['/tmp/next.npy'])], ['E2', new Set(['/tmp/fail.xml'])]]));
  assert.deepEqual(second, new Map([['E3', new Set(['/tmp/fresh.xml'])]]));
});

test('no same-step, later-than-next, or cross-episode attribution', () => {
  const first = {inputText:'', receipts:[{id:'r1', stdout:'field_alpha'}], nextText:'unrelated'};
  const later = {inputText:'unrelated', receipts:[{id:'r2', stdout:'field_beta'}], nextText:'field_alpha'};
  assert.deepEqual(labeledSteps([first,later]).map(row => [...row.values()][0].size), [0,0]);
  assert.deepEqual(labeledSteps([{...first, nextText:'field_alpha'}])[0].get('r1'), new Set(['field_alpha']));
  assert.deepEqual(labeledSteps([{...first, inputText:'field_alpha', nextText:'field_alpha'}])[0].get('r1'), new Set());
});

test('empty feedback remains evaluable, duplicate IDs within a batch fail', () => {
  const receipt = {id:'r1', stdout:'field_alpha'};
  assert.deepEqual(labeledSteps([{inputText:'x', receipts:[receipt]}]), [new Map([['r1', new Set()]])]);
  assert.throws(() => labeledSteps([{receipts:[receipt, receipt]}]), /duplicate/);
});

test('repeat-sensitive diagnostic counts again-used evidence, still excluding the current arguments', () => {
  const steps = [
    {inputText:'', receipts:[{id:'r1', stdout:'old_field echo_field'}], nextText:''},
    {inputText:'echo_field', receipts:[{id:'r2', stdout:'old_field echo_field'}],
     nextText:'open old_field and echo_field'},
  ];
  assert.equal(labeledSteps(steps)[1].get('r2').size, 0);
  assert.deepEqual(labeledSteps(steps, {includeSeen:true})[1].get('r2'), new Set(['old_field']));
});
