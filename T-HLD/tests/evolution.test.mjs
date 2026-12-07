import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { randomUUID } from 'node:crypto';
import { defaultPolicy, policyId } from '../src/policy.mjs';
import { evolve, selectCandidate, validateTrial, PendingEvaluationError } from '../src/evolution.mjs';

const usage = (tokens = 100, cost = 0.1) => ({ inputTokens: tokens - 10, outputTokens: 10, cost });
const variant = () => { const policy = defaultPolicy(); policy.schedule.stallSteps = 4; return policy; };
function trial(policy, overrides = {}) {
  return { runId: randomUUID(), taskId: 'case-1', split: 'validation', policyId: policyId(policy),
    conditionsId: 'fixture-env-model-budget-seed', score: 1, officialSuccess: true, complete: true, cleaned: true,
    activated: true, status: 'completed', usage: usage(), ...overrides };
}
async function fixture(t) {
  const out = await mkdtemp(join(tmpdir(), 'thld-learning-'));
  t.after(() => rm(out, { recursive: true, force: true }));
  const parent = defaultPolicy(), child = variant();
  return { out, parent, child, options: { out, parent,
    training: [trial(parent, { taskId: 'train-1', split: 'train', evidence: [{ type: 'failure', text: 'Repeated build noise hid the diagnostic.' }] })],
    validation: [{ taskId: 'case-1', conditionsId: 'fixture-env-model-budget-seed' },
      { taskId: 'case-2', conditionsId: 'fixture-env-model-budget-seed' }],
    testIds: ['test-1'], limits: { maxTokens: 10000, maxCost: 10 },
    propose: async () => ({ policy: child, hypothesis: 'Delay monitor until an additional unchanged observation.', usage: usage(30, 0.01) }),
    evaluate: async ({ policy, taskId, split, conditionsId }) => trial(policy, { taskId, split, conditionsId,
      usage: usage(policyId(policy) === policyId(parent) ? 100 : 70, 0.1) }) } };
}

test('learning runs both arms in alternating order, includes proposal usage, and reloads frozen selection', async t => {
  const { options, out, parent, child } = await fixture(t);
  const order = [], evaluate = options.evaluate;
  options.evaluate = async input => { order.push([input.taskId, policyId(input.policy)]); return evaluate(input); };
  const publication = await evolve(options);
  assert.equal(publication.policyId, policyId(child));
  assert.equal(publication.review.reason, 'efficiency_improved');
  assert.deepEqual(order, [['case-1', policyId(parent)], ['case-1', policyId(child)],
    ['case-2', policyId(child)], ['case-2', policyId(parent)]]);
  assert.equal(publication.learningUsage.inputTokens + publication.learningUsage.outputTokens, 370);
  assert.ok(Math.abs(publication.learningUsage.cost - 0.41) < 1e-9);
  assert.equal(JSON.parse(await readFile(join(out, 'selected.json'))).policyId, policyId(child));
  const never = () => assert.fail('A completed round must not spend again');
  assert.deepEqual(await evolve({ ...options, propose: never, evaluate: never }), publication);
});

test('same score with more tokens is rejected; cheaper engineering failure is also rejected', () => {
  const parent = defaultPolicy(), candidate = variant();
  assert.equal(selectCandidate(parent, candidate, [{ parent: trial(parent), candidate: trial(candidate,
    { usage: usage(150) }) }]).approved, false);
  assert.equal(selectCandidate(parent, candidate, [{ parent: trial(parent), candidate: trial(candidate,
    { usage: usage(50), status: 'protocol_error' }) }]).reason, 'engineering_regressed');
});

test('quality improvement can justify extra tokens while loss of a full success cannot', () => {
  const parent = defaultPolicy(), candidate = variant();
  assert.equal(selectCandidate(parent, candidate, [{ parent: trial(parent, { score: 0.5, officialSuccess: false }),
    candidate: trial(candidate, { usage: usage(150) }) }]).approved, true);
  const pairs = [
    { parent: trial(parent), candidate: trial(candidate, { score: 0.9, officialSuccess: false }) },
    { parent: trial(parent, { taskId: 'case-2', score: 0, officialSuccess: false }), candidate: trial(candidate, { taskId: 'case-2', score: 0.9, officialSuccess: false }) },
  ];
  assert.equal(selectCandidate(parent, candidate, pairs).reason, 'quality_regressed');
});

test('equal engineering failures cannot be promoted by stopping earlier and spending fewer tokens', () => {
  const parent = defaultPolicy(), candidate = variant();
  const review = selectCandidate(parent, candidate, [{
    parent: trial(parent, { score: 0, officialSuccess: false, status: 'protocol_error', usage: usage(100) }),
    candidate: trial(candidate, { score: 0, officialSuccess: false, status: 'protocol_error', usage: usage(20) }),
  }]);
  assert.equal(review.approved, false);
  assert.equal(review.reason, 'engineering_incomplete');
  const healthyFailure = selectCandidate(parent, candidate, [{
    parent: trial(parent, { score: 0, officialSuccess: false, status: 'completed', usage: usage(100) }),
    candidate: trial(candidate, { score: 0, officialSuccess: false, status: 'completed', usage: usage(20) }),
  }]);
  assert.equal(healthyFailure.approved, true);
});

test('a full functional score does not substitute for official whole-task success', () => {
  const parent = defaultPolicy(), candidate = variant();
  const partial = trial(candidate, { score: 1, officialSuccess: false, usage: usage(20) });
  assert.doesNotThrow(() => validateTrial(partial));
  const review = selectCandidate(parent, candidate, [{ parent: trial(parent), candidate: partial }]);
  assert.equal(review.approved, false);
  assert.equal(review.reason, 'quality_regressed');
  assert.equal(review.parent.successes, 1);
  assert.equal(review.candidate.successes, 0);
  assert.throws(() => validateTrial({ ...partial, officialSuccess: undefined }));
});

test('unknown in-flight evaluation is held; explicit original receipt resumes without replay', async t => {
  const { options, out } = await fixture(t);
  let paidCalls = 0, original;
  const evaluate = options.evaluate;
  options.evaluate = async input => {
    paidCalls++; original = await evaluate(input);
    throw new Error('Connection broke after dispatch');
  };
  await assert.rejects(evolve(options), /Connection broke/);
  const state = JSON.parse(await readFile(join(out, 'checkpoint.json')));
  assert.equal(state.inflight.kind, 'evaluation');
  await assert.rejects(evolve(options), PendingEvaluationError);
  assert.equal(paidCalls, 1);
  options.evaluate = evaluate;
  const result = await evolve({ ...options, recovery: { requestId: state.inflight.requestId, result: original } });
  assert.equal(result.review.approved, true);
  assert.equal(result.learningUsage.inputTokens + result.learningUsage.outputTokens, 370);
});

test('unknown proposal also blocks replay and the pending request identity must match', async t => {
  const { options } = await fixture(t);
  let calls = 0;
  options.propose = async () => { calls++; throw new Error('Unknown provider charge'); };
  await assert.rejects(evolve(options), /Unknown provider charge/);
  await assert.rejects(evolve({ ...options, recovery: { requestId: 'wrong', result: {} } }), PendingEvaluationError);
  assert.equal(calls, 1);
});

test('split contamination and protocol changes are rejected before any resumed dispatch', async t => {
  const { options } = await fixture(t);
  await assert.rejects(evolve({ ...options, validation: [{ taskId: 'train-1', conditionsId: 'env' }] }), /disjoint/);
  await assert.rejects(evolve({ ...options, testIds: ['case-1'] }), /disjoint/);
  await assert.rejects(evolve({ ...options, training: [{ ...options.training[0], split: 'test' }] }), /split mismatch/);
  await evolve(options);
  await assert.rejects(evolve({ ...options, limits: { maxTokens: 20000, maxCost: 10 } }), /protocol mismatch/);
});

test('incomplete official grade, missing usage, missing activation and cleanup failure are refused', () => {
  const parent = defaultPolicy();
  for (const patch of [{ score: NaN }, { complete: false }, { cleaned: false }, { activated: false },
    { usage: { ...usage(), unknown: true } }, { usage: { inputTokens: 50, outputTokens: 10 } },
    { cleanupErrors: ['orphan process'] }]) assert.throws(() => validateTrial(trial(parent, patch)));
});

test('wrong evaluation condition is archived and held instead of silently paired', async t => {
  const { options, out } = await fixture(t);
  options.evaluate = async ({ policy, taskId }) => trial(policy, { taskId, conditionsId: 'other-model' });
  await assert.rejects(evolve(options), /conditionsId mismatch/);
  const checkpoint = JSON.parse(await readFile(join(out, 'checkpoint.json')));
  assert.equal(checkpoint.results.length, 0);
  const response = JSON.parse(await readFile(join(out, `response-${checkpoint.inflight.requestId}.json`)));
  assert.equal(response.conditionsId, 'other-model');
  await assert.rejects(evolve(options), PendingEvaluationError);
});

test('host overspend is recorded and stops future calls and publication', async t => {
  const { options, child, out } = await fixture(t);
  options.limits = { maxTokens: 25, maxCost: 1 };
  options.propose = async ({ budget }) => {
    assert.equal(budget.maxTokens, 25);
    return { policy: child, hypothesis: 'Bounded test of a misbehaving host', usage: usage(30) };
  };
  options.evaluate = () => assert.fail('Budget exhausted before evaluation');
  await assert.rejects(evolve(options), /budget exhausted/);
  const checkpoint = JSON.parse(await readFile(join(out, 'checkpoint.json')));
  assert.equal(checkpoint.usage.inputTokens + checkpoint.usage.outputTokens, 30);
  await assert.rejects(readFile(join(out, 'selected.json')), { code: 'ENOENT' });
});

test('concurrent coordinators cannot spend through one checkpoint', async t => {
  const { options } = await fixture(t);
  let release;
  let started;
  const ready = new Promise(resolve => { started = resolve; });
  const gate = new Promise(resolve => { release = resolve; });
  const propose = options.propose;
  options.propose = async input => { started(); await gate; return propose(input); };
  const first = evolve(options);
  await ready;
  await assert.rejects(evolve(options), /locked/);
  release();
  await first;
});

test('interrupted synthetic learning cannot resume as production or publish a downgraded receipt', async t => {
  const { options, out } = await fixture(t);
  const evaluate = options.evaluate;
  let receipt, calls = 0;
  options.evaluate = async input => {
    calls++; receipt = { ...await evaluate(input), synthetic: true };
    throw new Error('Interrupted synthetic evaluator');
  };
  await assert.rejects(evolve({ ...options, synthetic: true }), /Interrupted synthetic/);
  const checkpoint = JSON.parse(await readFile(join(out, 'checkpoint.json')));
  assert.equal(checkpoint.protocol.synthetic, true);
  const recovery = { requestId: checkpoint.inflight.requestId, result: receipt };
  await assert.rejects(evolve({ ...options, synthetic: false, recovery }), /protocol mismatch/);
  await assert.rejects(evolve({ ...options, recovery }), /protocol mismatch/);
  assert.equal(calls, 1);
  await assert.rejects(readFile(join(out, 'selected.json')), { code: 'ENOENT' });
  const publication = await evolve({ ...options, synthetic: true, evaluate, recovery });
  assert.equal(publication.synthetic, true);
  assert.equal(JSON.parse(await readFile(join(out, 'selected.json'))).synthetic, true);
});

test('production learning rejects synthetic training, proposal and evaluation receipts', async t => {
  const { options, out } = await fixture(t);
  await assert.rejects(evolve({ ...options, training: [{ ...options.training[0], synthetic: true }] }), /Synthetic training/);
  let proposed = false;
  await assert.rejects(evolve({ ...options, out: join(out, 'proposal'), propose: async input => {
    proposed = true; return { ...await options.propose(input), synthetic: true };
  } }), /Synthetic response/);
  assert.equal(proposed, true);
  await assert.rejects(evolve({ ...options, out: join(out, 'evaluation'), evaluate: async input => ({ ...await options.evaluate(input), synthetic: true }) }), /Synthetic response/);
  await assert.rejects(evolve({ ...options, synthetic: 'false' }), /synthetic must be boolean/);
});
