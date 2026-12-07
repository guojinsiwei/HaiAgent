import test from 'node:test';
import assert from 'node:assert/strict';
import { Workflow, DEFAULT_POLICY } from '../src/policy.mjs';
import { Trial, assess } from '../src/evolution.mjs';

const parent = new Workflow(DEFAULT_POLICY);
const changed = (() => { const value = structuredClone(DEFAULT_POLICY); value.name = 'candidate'; value.signals.noInformation = 4; return new Workflow(value); })();
const trial = (taskId, workflow, score, tokens, extra = {}) => new Trial({ taskId, split: 'validation', workflowId: workflow.identity, comparisonKey: `same-${taskId}`, score, tokens, unknownUsage: 0, activations: 1, episodeStatus: 'submitted', ...extra });

test('evolution accepts equal correctness only with a material paired token gain', () => {
  const old = [trial('a', parent, 1, 100), trial('b', parent, 0, 100)];
  const efficient = [trial('a', changed, 1, 80), trial('b', changed, 0, 80)];
  assert.equal(assess(parent, changed, old, efficient).approved, true);
  const expensive = [trial('a', changed, 1, 110), trial('b', changed, 0, 110)];
  assert.equal(assess(parent, changed, old, expensive).approved, false);
});

test('evolution rejects any success regression even if tokens fall sharply', () => {
  const old = [trial('a', parent, 1, 100), trial('b', parent, 1, 100)];
  const regressed = [trial('a', changed, 1, 1), trial('b', changed, 0, 1)];
  const review = assess(parent, changed, old, regressed);
  assert.equal(review.correctnessSafe, false);
  assert.equal(review.approved, false);
});

test('selection rejects unknown usage and mismatched experimental conditions', () => {
  const old = [trial('a', parent, 1, 100)];
  assert.throws(() => assess(parent, changed, old, [trial('a', changed, 1, 80, { unknownUsage: 1 })]), /known provider usage/);
  assert.throws(() => assess(parent, changed, old, [new Trial({ ...trial('a', changed, 1, 80).toJSON(), comparisonKey: 'different' })]), /conditions differ/);
});
