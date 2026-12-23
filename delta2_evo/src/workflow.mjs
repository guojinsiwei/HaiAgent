import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';

// Only these semantic-route events may dispatch additional planning stages.
export const workflowTriggers = Object.freeze([
  'failed_check_loop', 'monitor_stalled', 'repeated_failure_family',
  'repeated_observation_loop', 'repeated_runtime_diagnostic', 'completion_review_stalled',
  'route_window', 'initial', 'rejection_loop'
]);
export const schedules = Object.freeze([
  Object.freeze(['plan']),
  Object.freeze(['propose', 'plan']),
  Object.freeze(['propose', 'compare', 'plan'])
]);

export function scheduleLevel(nodes) {
  if (!Array.isArray(nodes)) return -1;
  return schedules.findIndex(seq => seq.length === nodes.length &&
    seq.every((node, index) => nodes[index] === node));
}

function record(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
    [null, Object.prototype].includes(Object.getPrototypeOf(value));
}

export function makeWorkflow(input) {
  if (!record(input) || Object.keys(input).sort().join(',') !== 'branches,version' ||
      input.version !== 1 || !record(input.branches)) throw new Error('Invalid workflow schema');
  const branches = {};
  for (const trigger of Object.keys(input.branches).sort()) {
    if (!workflowTriggers.includes(trigger)) throw new Error('Unknown workflow trigger: ' + trigger);
    const level = scheduleLevel(input.branches[trigger]);
    if (level < 0) throw new Error('Invalid executable schedule for ' + trigger);
    if (level > 0) branches[trigger] = schedules[level];
  }
  const workflow = Object.freeze({version:1, branches:Object.freeze(branches)});
  const id = createHash('sha256').update(JSON.stringify(workflow)).digest('hex');
  return Object.freeze({id, workflow});
}

export const seedWorkflow = () => makeWorkflow({version:1, branches:{}});

export function checkWorkflow(snapshot) {
  const artifact = makeWorkflow(snapshot?.workflow);
  if (snapshot.id !== artifact.id) throw new Error('Workflow checksum mismatch');
  return artifact;
}

// The solver receives executable stages only. Task IDs and training records live
// in the evolution process, even when both consume the same on-disk artifact.
export function readWorkflow(file) {
  if (file === undefined || file === null) return seedWorkflow();
  return checkWorkflow(JSON.parse(readFileSync(file, 'utf8')));
}
