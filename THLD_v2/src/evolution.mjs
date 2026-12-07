import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { Workflow } from './policy.mjs';
import { exactObject, integer, nonempty, stableJson } from './util.mjs';

const TERMINAL = new Set(['submitted', 'stopped', 'unverified']);

export class Trial {
  constructor(value) {
    exactObject(value, ['taskId', 'split', 'workflowId', 'comparisonKey', 'score', 'tokens', 'unknownUsage', 'activations', 'episodeStatus'], 'trial');
    this.taskId = nonempty(value.taskId, 'taskId', 300);
    this.split = value.split;
    if (!['train', 'validation', 'test'].includes(this.split)) throw new Error('invalid trial split');
    this.workflowId = nonempty(value.workflowId, 'workflowId', 128);
    this.comparisonKey = nonempty(value.comparisonKey, 'comparisonKey', 256);
    if (typeof value.score !== 'number' || !Number.isFinite(value.score) || value.score < 0 || value.score > 1) throw new Error('official score must be in 0..1');
    this.score = value.score;
    this.tokens = integer(value.tokens, { min: 0, label: 'tokens' });
    this.unknownUsage = integer(value.unknownUsage, { min: 0, label: 'unknownUsage' });
    this.activations = integer(value.activations, { min: 1, label: 'activations' });
    if (!TERMINAL.has(value.episodeStatus)) throw new Error('trial must be a completed method episode');
    this.episodeStatus = value.episodeStatus;
    Object.freeze(this);
  }
  toJSON() { return { ...this }; }
}

function indexTrials(rows, workflowId) {
  const result = new Map();
  for (const item of rows) {
    const trial = item instanceof Trial ? item : new Trial(item);
    if (trial.split !== 'validation' || trial.workflowId !== workflowId || result.has(trial.taskId)) throw new Error('invalid paired validation trials');
    if (trial.unknownUsage) throw new Error('candidate selection requires fully known provider usage');
    result.set(trial.taskId, trial);
  }
  return result;
}

export function assess(parent, candidate, parentTrials, candidateTrials, trainingIds = []) {
  if (!(parent instanceof Workflow) || !(candidate instanceof Workflow) || parent.identity === candidate.identity) throw new Error('distinct workflows required');
  const before = indexTrials(parentTrials, parent.identity);
  const after = indexTrials(candidateTrials, candidate.identity);
  if (!before.size || stableJson([...before.keys()].sort()) !== stableJson([...after.keys()].sort())) throw new Error('paired validation task sets differ');
  if ([...before.keys()].some(id => trainingIds.includes(id))) throw new Error('training and validation tasks overlap');
  for (const id of before.keys()) if (before.get(id).comparisonKey !== after.get(id).comparisonKey) throw new Error('paired conditions differ');
  const totals = group => ({
    score: [...group.values()].reduce((sum, trial) => sum + trial.score, 0),
    successes: [...group.values()].filter(trial => trial.score === 1).length,
    tokens: [...group.values()].reduce((sum, trial) => sum + trial.tokens, 0),
    protocolFailures: [...group.values()].filter(trial => trial.episodeStatus === 'unverified').map(trial => trial.taskId)
  });
  const old = totals(before), next = totals(after);
  const correctnessSafe = next.successes >= old.successes && next.score >= old.score;
  const qualityGain = next.successes > old.successes && next.tokens <= old.tokens * 1.3;
  const efficiencyGain = next.successes === old.successes && next.score === old.score && next.tokens <= old.tokens * 0.9;
  const approved = correctnessSafe && next.protocolFailures.length === 0 && (qualityGain || efficiencyGain);
  return { approved, parent: old, candidate: next, correctnessSafe, qualityGain, efficiencyGain,
    developmentOnly: true, productionReady: false, requiresIndependentConfirmation: true };
}

export async function evolve({ parent, training, validationIds, propose, evaluate, out }) {
  if (!(parent instanceof Workflow) || typeof propose !== 'function' || typeof evaluate !== 'function') throw new TypeError('invalid evolution callbacks');
  if (!Array.isArray(training) || !training.length || !Array.isArray(validationIds) || !validationIds.length || new Set(validationIds).size !== validationIds.length) throw new Error('nonempty unique training and validation sets required');
  const trainingIds = training.map(row => nonempty(row.taskId, 'training taskId', 300));
  if (new Set(trainingIds).size !== trainingIds.length || trainingIds.some(id => validationIds.includes(id))) throw new Error('training tasks must be unique and disjoint');
  if (training.some(row => row.workflowId !== parent.identity || row.split !== 'train' || row.officialScore === undefined || row.unknownUsage)) throw new Error('training experience must have official scores, known usage, and parent activation');
  const directory = resolve(out);
  await mkdir(directory, { recursive: false });
  const save = (name, value) => writeFile(join(directory, name), `${JSON.stringify(value, null, 2)}\n`, { flag: 'wx' });
  const intent = { parent: parent.toJSON(), training,
    instruction: 'Propose {workflow,hypothesis}. Modify only declared role paths, signal thresholds, and strategies. Keep the fixed interpreter, evidence rules, task obligations, DSH permissions, budgets, and independent Critic finish path.' };
  await save('intent.json', intent);
  const proposal = await propose(structuredClone(intent));
  exactObject(proposal, ['workflow', 'hypothesis'], 'evolution proposal');
  nonempty(proposal.hypothesis, 'mechanism hypothesis', 5000);
  const candidate = new Workflow(proposal.workflow);
  if (candidate.identity === parent.identity) throw new Error('candidate is unchanged');
  await save('proposal.json', { ...proposal, workflowId: candidate.identity });
  const groups = { parent: [], candidate: [] };
  for (let index = 0; index < validationIds.length; index++) {
    const taskId = validationIds[index];
    const order = index % 2 ? [['candidate', candidate], ['parent', parent]] : [['parent', parent], ['candidate', candidate]];
    for (const [label, workflow] of order) {
      await save(`${index}-${label}-intent.json`, { taskId, workflowId: workflow.identity });
      const trial = new Trial(await evaluate(taskId, workflow));
      if (trial.taskId !== taskId) throw new Error('evaluator returned the wrong task');
      groups[label].push(trial);
      await save(`${index}-${label}-result.json`, trial.toJSON());
    }
  }
  const review = assess(parent, candidate, groups.parent, groups.candidate, trainingIds);
  await save('review.json', review);
  await save('selected.json', { workflow: (review.approved ? candidate : parent).toJSON(), workflowId: review.approved ? candidate.identity : parent.identity,
    developmentOnly: true, productionReady: false, requiresIndependentConfirmation: true });
  return review;
}

export async function loadWorkflow(path) { return new Workflow(JSON.parse(await readFile(path, 'utf8'))); }
