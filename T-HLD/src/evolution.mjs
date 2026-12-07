import { mkdir, readFile, writeFile, rename, rm } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { validatePolicy, policyId } from './policy.mjs';

const clone = value => structuredClone(value);
const healthy = status => ['completed', 'submitted'].includes(status);
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const requireValue = (ok, message) => { if (!ok) throw new Error(message); };
const nonempty = value => typeof value === 'string' && value.trim().length > 0;
const finite = value => typeof value === 'number' && Number.isFinite(value) && value >= 0;
const count = value => Number.isSafeInteger(value) && value >= 0;

export class PendingEvaluationError extends Error {
  constructor(pending) {
    super(`Unsettled ${pending.kind} ${pending.requestId}; reconcile the original result before continuing`);
    this.name = 'PendingEvaluationError';
    this.pending = clone(pending);
  }
}

/** Settled provider usage, including every role and repair call. cost uses one host-defined currency. */
export function validateUsage(usage) {
  requireValue(usage && count(usage.inputTokens) && count(usage.outputTokens)
    && count(usage.cacheReadTokens ?? 0) && count(usage.cacheWriteTokens ?? 0)
    && finite(usage.cost) && (usage.unknown === undefined || usage.unknown === false || usage.unknown === 0), 'Complete settled usage is required');
  return { inputTokens: usage.inputTokens, outputTokens: usage.outputTokens,
    cacheReadTokens: usage.cacheReadTokens ?? 0, cacheWriteTokens: usage.cacheWriteTokens ?? 0, cost: usage.cost };
}

const totalTokens = usage => usage.inputTokens + usage.outputTokens + (usage.cacheReadTokens ?? 0) + (usage.cacheWriteTokens ?? 0);

/** A trusted evaluator supplies official grades; agent completion claims cannot substitute for this receipt. */
export function validateTrial(trial, expected = {}) {
  requireValue(trial && nonempty(trial.runId) && nonempty(trial.taskId)
    && nonempty(trial.policyId) && nonempty(trial.conditionsId), 'Trial identities are required');
  requireValue(['train', 'validation', 'test'].includes(trial.split), 'Invalid trial split');
  requireValue(trial.complete === true && trial.cleaned === true && trial.activated === true
    && nonempty(trial.status) && finite(trial.score) && trial.score <= 1 && typeof trial.officialSuccess === 'boolean',
  'Complete official grade, cleanup, status and actual policy activation are required');
  requireValue(!trial.cleanupErrors?.length, 'Cleanup errors invalidate a trial');
  for (const key of ['taskId', 'policyId', 'conditionsId', 'split']) {
    if (expected[key] !== undefined) requireValue(trial[key] === expected[key], `Trial ${key} mismatch`);
  }
  return { ...clone(trial), usage: validateUsage(trial.usage) };
}

function summarize(trials) {
  return trials.reduce((sum, trial) => ({
    score: sum.score + trial.score,
    successes: sum.successes + Number(trial.officialSuccess),
    engineeringErrors: sum.engineeringErrors + Number(!healthy(trial.status)),
    tokens: sum.tokens + totalTokens(trial.usage),
    cost: sum.cost + trial.usage.cost,
  }), { score: 0, successes: 0, engineeringErrors: 0, tokens: 0, cost: 0 });
}

/** Paired quality gates precede efficiency selection. This is development selection, not a significance test. */
export function selectCandidate(parent, candidate, pairs) {
  validatePolicy(parent); validatePolicy(candidate);
  requireValue(Array.isArray(pairs) && pairs.length > 0, 'Nonempty paired evaluation required');
  const seen = new Set();
  for (const pair of pairs) {
    validateTrial(pair.parent, { policyId: policyId(parent), split: 'validation' });
    validateTrial(pair.candidate, { policyId: policyId(candidate), split: 'validation',
      taskId: pair.parent.taskId, conditionsId: pair.parent.conditionsId });
    requireValue(!seen.has(pair.parent.taskId), 'Duplicate paired task');
    requireValue(pair.parent.runId !== pair.candidate.runId, 'Pairs require independent runs');
    seen.add(pair.parent.taskId);
  }
  const a = summarize(pairs.map(p => p.parent)), b = summarize(pairs.map(p => p.candidate));
  const quality = b.score >= a.score && b.successes >= a.successes
    && pairs.every(p => !p.parent.officialSuccess || p.candidate.officialSuccess);
  const engineering = b.engineeringErrors <= a.engineeringErrors;
  const better = b.score > a.score || b.successes > a.successes;
  // An equally broken candidate may stop earlier and look cheap. Pure efficiency
  // promotion requires every candidate run to finish with a healthy method status.
  const cheaper = b.engineeringErrors === 0 && b.tokens < a.tokens && b.cost <= a.cost;
  const approved = policyId(parent) !== policyId(candidate) && quality && engineering && (better || cheaper);
  return { approved, parent: a, candidate: b, reason: !quality ? 'quality_regressed'
    : !engineering ? 'engineering_regressed' : !better && b.engineeringErrors > 0 ? 'engineering_incomplete'
      : approved ? (better ? 'quality_improved' : 'efficiency_improved')
      : 'no_improvement', scope: 'paired development selection' };
}

async function readJSON(path) { return JSON.parse(await readFile(path, 'utf8')); }
async function atomicJSON(path, value) {
  const temporary = `${path}.${randomUUID()}.tmp`;
  await writeFile(temporary, JSON.stringify(value, null, 2) + '\n', { flag: 'wx' });
  await rename(temporary, path);
}

function protocolFor(options) {
  validatePolicy(options.parent);
  requireValue(options.synthetic === undefined || typeof options.synthetic === 'boolean', 'synthetic must be boolean');
  const synthetic = options.synthetic === true;
  requireValue(Array.isArray(options.training) && options.training.length > 0, 'Training receipts required');
  const tasks = new Set(), runs = new Set();
  const training = options.training.map(row => {
    const trial = validateTrial(row, { policyId: policyId(options.parent), split: 'train' });
    requireValue(synthetic || trial.synthetic !== true, 'Synthetic training receipt is ineligible for production');
    requireValue(!tasks.has(trial.taskId) && !runs.has(trial.runId), 'Training tasks and runs must be unique');
    tasks.add(trial.taskId); runs.add(trial.runId);
    requireValue(trial.evidence === undefined || (Array.isArray(trial.evidence)
      && JSON.stringify(trial.evidence).length <= 32000), 'Bounded training evidence required');
    return trial;
  });
  const validation = options.validation;
  requireValue(Array.isArray(validation) && validation.length > 0, 'Validation tasks required');
  const testIds = options.testIds ?? [];
  requireValue(Array.isArray(testIds) && testIds.every(nonempty), 'Invalid test IDs');
  requireValue(!testIds.some(id => tasks.has(id)), 'Train/test overlap');
  const heldOut = new Set(testIds), validated = new Set();
  for (const entry of validation) {
    requireValue(entry && nonempty(entry.taskId) && nonempty(entry.conditionsId), 'Validation identities required');
    requireValue(!tasks.has(entry.taskId) && !validated.has(entry.taskId) && !heldOut.has(entry.taskId),
      'Training, validation and test must be disjoint; duplicates are forbidden');
    validated.add(entry.taskId);
  }
  const limits = options.limits ?? { maxTokens: 1000000, maxCost: 100 };
  requireValue(count(limits.maxTokens) && limits.maxTokens > 0 && finite(limits.maxCost) && limits.maxCost > 0,
    'Finite positive learning budgets required');
  return clone({ version: 1, parent: options.parent, training, validation, testIds, limits, synthetic });
}

function remaining(state) {
  return { maxTokens: state.protocol.limits.maxTokens - totalTokens(state.usage),
    maxCost: state.protocol.limits.maxCost - state.usage.cost };
}

function acceptResult(state, result) {
  const pending = state.inflight;
  requireValue(state.protocol.synthetic || result?.synthetic !== true, 'Synthetic response is ineligible for production');
  const usage = validateUsage(result?.usage);
  if (pending.kind === 'proposal') {
    requireValue(result && nonempty(result.hypothesis) && result.hypothesis.length <= 4000,
      'Proposal requires a bounded mechanism hypothesis');
    validatePolicy(result.policy);
    requireValue(policyId(result.policy) !== policyId(state.protocol.parent), 'Unchanged candidate');
    state.proposal = clone(result);
  } else {
    const policy = pending.arm === 'parent' ? state.protocol.parent : state.proposal.policy;
    const trial = validateTrial(result, { taskId: pending.taskId, split: 'validation',
      conditionsId: pending.conditionsId, policyId: policyId(policy) });
    const known = [...state.protocol.training, ...state.results.map(r => r.trial)];
    requireValue(!known.some(t => t.runId === trial.runId), 'Evaluation reused a previous run');
    state.results.push({ pair: pending.pair, arm: pending.arm, requestId: pending.requestId, trial });
  }
  for (const key of ['inputTokens', 'outputTokens', 'cacheReadTokens', 'cacheWriteTokens', 'cost']) state.usage[key] = (state.usage[key] ?? 0) + usage[key];
  state.completedRequests.push(pending.requestId);
  state.inflight = null;
}

/**
 * One clean-room learning round. Hosts enforce each provided remaining budget during propose/evaluate.
 * Persisted intent precedes calls. A transport crash leaves an explicit hold: recovery must carry the
 * original request's result, never a replacement attempt. Resume never retries an unsettled call.
 * Training cost is reported separately; learning usage includes proposal and both validation arms.
 */
export async function evolve(options) {
  const protocol = protocolFor(options), root = resolve(options.out);
  const checkpoint = join(root, 'checkpoint.json'), lock = join(root, 'evolution.lock');
  await mkdir(root, { recursive: true });
  try { await mkdir(lock); }
  catch (error) { if (error.code === 'EEXIST') throw new Error('Evolution directory is locked; do not run concurrent coordinators'); throw error; }
  try {
    await writeFile(join(lock, 'owner.json'), JSON.stringify({ pid: process.pid, started: new Date().toISOString() }));
    let state;
    try { state = await readJSON(checkpoint); }
    catch (error) {
      if (error.code !== 'ENOENT') throw error;
      state = { version: 1, protocol, protocolId: hash(protocol), status: 'learning', proposal: null,
        inflight: null, results: [], completedRequests: [], usage: { inputTokens: 0, outputTokens: 0, cacheReadTokens: 0, cacheWriteTokens: 0, cost: 0 } };
      await atomicJSON(checkpoint, state);
    }
    requireValue(state.version === 1 && state.protocolId === hash(protocol)
      && hash(state.protocol) === state.protocolId, 'Resume protocol mismatch');
    if (state.inflight) {
      const recovery = options.recovery;
      if (!recovery || recovery.requestId !== state.inflight.requestId) throw new PendingEvaluationError(state.inflight);
      await atomicJSON(join(root, `response-${state.inflight.requestId}.json`), recovery.result);
      const next = clone(state); acceptResult(next, recovery.result); state = next;
      await atomicJSON(checkpoint, state);
    } else requireValue(!options.recovery, 'No pending request matches this recovery');

    const execute = async (pending, callback, input) => {
      const budget = remaining(state);
      requireValue(budget.maxTokens > 0 && budget.maxCost > 0, 'Learning budget exhausted');
      requireValue(typeof callback === 'function', `Missing ${pending.kind} callback`);
      state.inflight = { ...pending, requestId: randomUUID() };
      await atomicJSON(checkpoint, state);
      const result = await callback({ ...clone(input), requestId: state.inflight.requestId, budget });
      // Save even an invalid paid response for reconciliation, without automatically replaying it.
      await atomicJSON(join(root, `response-${state.inflight.requestId}.json`), result);
      const next = clone(state); acceptResult(next, result); state = next;
      await atomicJSON(checkpoint, state);
    };

    if (!state.proposal) await execute({ kind: 'proposal' }, options.propose, {
      parent: protocol.parent,
      experience: protocol.training.map(t => ({ taskId: t.taskId, score: t.score, status: t.status,
        usage: t.usage, evidence: t.evidence ?? [] })),
      instruction: 'Propose {policy,hypothesis,usage}. Change scheduling, filtered context or role strategy. '
        + 'Use training evidence only; retain tool permissions, official grading and shared budgets.' });
    for (let pair = 0; pair < protocol.validation.length; pair++) {
      const order = pair % 2 ? ['candidate', 'parent'] : ['parent', 'candidate'];
      for (const arm of order) {
        if (state.results.some(r => r.pair === pair && r.arm === arm)) continue;
        const entry = protocol.validation[pair];
        await execute({ kind: 'evaluation', pair, arm, ...entry }, options.evaluate, {
          ...entry, split: 'validation', policy: arm === 'parent' ? protocol.parent : state.proposal.policy });
      }
    }
    const budget = remaining(state);
    requireValue(budget.maxTokens >= 0 && budget.maxCost >= 0, 'Host exceeded the learning budget; candidate cannot be published');
    const pairs = protocol.validation.map((_, i) => Object.fromEntries(
      state.results.filter(r => r.pair === i).map(r => [r.arm, r.trial])));
    const review = selectCandidate(protocol.parent, state.proposal.policy, pairs);
    const selected = review.approved ? state.proposal.policy : protocol.parent;
    const publication = { version: 1, policy: selected, policyId: policyId(selected), review,
      learningUsage: state.usage, trainingUsage: summarize(protocol.training), protocolId: state.protocolId,
      synthetic: state.protocol.synthetic, validationRuns: state.results.map(r => ({requestId:r.requestId, runId:r.trial.runId, taskId:r.trial.taskId, policyId:r.trial.policyId})) };
    // Publication is reproducible and immutable. A restart after publication verifies the frozen bytes.
    const selectedPath = join(root, 'selected.json');
    try { await writeFile(selectedPath, JSON.stringify(publication, null, 2) + '\n', { flag: 'wx' }); }
    catch (error) {
      if (error.code !== 'EEXIST') throw error;
      requireValue(hash(await readJSON(selectedPath)) === hash(publication), 'Frozen selection differs from checkpoint');
    }
    state.status = 'complete'; state.review = review; state.selectedPolicyId = policyId(selected);
    await atomicJSON(checkpoint, state);
    return clone(publication);
  } finally { await rm(lock, { recursive: true, force: true }); }
}

