import { createHash } from 'node:crypto';

export function defaultPolicy() {
  return {
    version: 2,
    filter: { maxChars: 6000 },
    context: { recentEvidence: 6, maxChars: 16000 },
    schedule: { stallSteps: 3, maxAuxCalls: 12 },
    strategies: {
      planner: 'Choose one executable route. Reuse a productive route. When stalled, change the key hypothesis, mechanism or target using shown execution evidence. Treat failedRoutes as fallible summaries: avoid repeating an abandoned approach unless new observations show its obstacle has changed. State observable completion checks derived from the original task.',
      solver: 'Work along the current route. Read omitted raw evidence when necessary. Verify changes against the original task before submitting.',
      monitor: 'Identify a concrete obstacle in the supplied evidence. Repeated successful commands with changing timings can still be stagnation. Check task-level progress against route checks; numeric noise alone is not progress. Replan when probes repeat without progress.',
      critic: 'Judge the original task using shown execution evidence. Missing or failed checks require further work. Do not accept an assertion made by the solver as proof.'
    },
    flow: { initial: ['planner'], stalled: ['monitor', 'planner'], finish: ['critic'] }
  };
}

function keys(value, expected, label) {
  if (!value || typeof value !== 'object' || Array.isArray(value) ||
      Object.keys(value).sort().join() !== [...expected].sort().join()) throw new Error(`Invalid ${label} fields`);
}
function integer(value, min, max, label) {
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new Error(`Invalid ${label}`);
}
export function validatePolicy(value) {
  keys(value, ['version','filter','context','schedule','strategies','flow'], 'policy');
  if (![1,2].includes(value.version)) throw new Error('Unsupported policy version');
  keys(value.filter, ['maxChars'], 'filter');
  integer(value.filter.maxChars, 1000, 12000, 'filter.maxChars');
  keys(value.context, ['recentEvidence','maxChars'], 'context');
  integer(value.context.recentEvidence, 1, 12, 'context.recentEvidence');
  integer(value.context.maxChars, 8000, 32000, 'context.maxChars');
  keys(value.schedule, ['stallSteps','maxAuxCalls'], 'schedule');
  integer(value.schedule.stallSteps, 2, 10, 'schedule.stallSteps');
  integer(value.schedule.maxAuxCalls, 3, 24, 'schedule.maxAuxCalls');
  keys(value.strategies, ['planner','solver','monitor','critic'], 'strategies');
  for (const [role, text] of Object.entries(value.strategies)) {
    if (typeof text !== 'string' || !text.trim() || text.length > 2000) throw new Error(`Invalid ${role} strategy`);
  }
  keys(value.flow, ['initial','stalled','finish'], 'flow');
  for (const [event, path] of Object.entries(value.flow)) {
    if (!Array.isArray(path) || path.length < 1 || path.length > 3 ||
        path.some(role => !['planner','monitor','critic'].includes(role)) || new Set(path).size !== path.length)
      throw new Error(`Invalid ${event} flow`);
  }
  if (!value.flow.initial.includes('planner') || value.flow.finish.at(-1) !== 'critic')
    throw new Error('Initial planner and final critic are required');
  return structuredClone(value);
}

function canonical(value) {
  if (Array.isArray(value)) return value.map(canonical);
  if (value && typeof value === 'object') return Object.fromEntries(Object.keys(value).sort().map(k => [k,canonical(value[k])]));
  return value;
}
export function policyId(value) {
  return createHash('sha256').update(JSON.stringify(canonical(validatePolicy(value)))).digest('hex');
}
