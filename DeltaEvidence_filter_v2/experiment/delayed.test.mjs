import test from 'node:test';
import assert from 'node:assert/strict';
import {delayedSteps} from './delayed.mjs';

function chain(inputs, batches) {
  let id=0;
  return inputs.map((inputText,i) => ({
    inputText,nextText:inputs[i+1]??'',
    receipts:(batches[i]??['']).map(stdout=>({id:'E'+ ++id,stdout,stderr:''})),
  }));
}

test('the first native reuse at lag 2, 3 or 4 counts once per receipt',() => {
  const steps=chain(['inspect','inspect again','open second.csv','use third.csv','format fourth.csv second.csv','inspect fifth.csv'],
    [['second.csv third.csv fourth.csv fifth.csv']]);
  assert.deepEqual(delayedSteps(steps)[0].get('E1'),new Set(['second.csv','third.csv','fourth.csv']));
});

test('terms used immediately or known before the receipt never become delayed new evidence',() => {
  const steps=chain(['check seen_input.csv','collect','load fast_item.csv','compare fast_item.csv seen_input.csv seen_output.csv'],
    [['seen_output.csv'],['fast_item.csv seen_output.csv seen_input.csv']]);
  assert.deepEqual(delayedSteps(steps)[1].get('E2'),new Set());
});

test('later result reappearance blocks attribution but an input consumes before its own result',() => {
  const steps=chain(['list','check status','load muted.csv real.csv'],[['muted.csv real.csv'],['muted.csv'],['real.csv']]);
  assert.deepEqual(delayedSteps(steps)[0].get('E1'),new Set(['real.csv']));
  assert.deepEqual(delayedSteps(steps)[1].get('E2'),new Set());
});

test('a missing or mismatched adjacency cannot be crossed',() => {
  for (const boundary of ['', 'different observed next invocation']) {
    const steps=chain(['inspect','fetch','format result.csv'],[['result.csv']]);
    steps[1].nextText=boundary;
    assert.deepEqual(delayedSteps(steps)[0].get('E1'),new Set());
  }
});

test('ambiguous co-batched evidence has no owner and unique stderr evidence remains attributable',() => {
  const steps=chain(['inspect','check','compare both.csv unique_left.csv from_error.csv'],
    [['both.csv unique_left.csv','both.csv']]);
  steps[0].receipts[1].stderr='from_error.csv';
  const labels=delayedSteps(steps)[0];
  assert.deepEqual(labels.get('E1'),new Set(['unique_left.csv']));
  assert.deepEqual(labels.get('E2'),new Set(['from_error.csv']));
});
