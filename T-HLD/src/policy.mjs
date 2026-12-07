import { createHash } from 'node:crypto';

export function defaultPolicy() {
  return {
    version: 4,
    filter: { maxChars: 3000 },
    context: { recentEvidence: 6, maxChars: 12000 },
    schedule: { stallSteps: 3, maxAuxCalls: 48, noProgressSteps: 16 },
    strategies: {
      planner: 'Choose one executable route with observable task checks. On stagnation change the mechanism, hypothesis or target based on cited observations. Do not repeat an abandoned approach without new evidence that its obstacle has changed.',
      solver: 'Solve every original requirement and validate the resulting artifacts. Routes and stagnation warnings are advisory; keep working when a check is unfamiliar or a role response is invalid. Change an unproductive mechanism using observed evidence. Repeated checks are allowed when they help correctness. Use thld_evidence for omitted output.',
      monitor: 'Review task checks against actual observations. Timing noise and new wording do not establish progress. Cite successful evidence for any claimed progress. Request a new route when the current mechanism is stalled.',
      critic: 'Check every original requirement against actual execution, not source inspection or an exit code alone. Demand end-to-end runs on the stated runtime/library versions and required process counts, validate final artifacts and parameter definitions, and distinguish proxy metrics from the requested criteria. For asynchronous APIs or persistent services, check readiness and continued behavior after the initiating function returns, including default wait behavior when relevant; immediate output and startup logs alone do not verify those requirements. A high fit score, successful import or static algorithm description is insufficient. Keep missing checks actionable and continue work; never use private grader answers. Your acceptance permits external grading only.'
    },
    flow: { initial: ['planner'], stalled: ['monitor', 'planner'], finish: ['critic'] }
  };
}

function object(value, fields, name) {
  if (!value || typeof value !== 'object' || Array.isArray(value) || Object.keys(value).sort().join() !== [...fields].sort().join()) throw new Error(`Invalid ${name} fields`);
}
function integer(value, min, max, name) {
  if (!Number.isSafeInteger(value) || value < min || value > max) throw new Error(`Invalid ${name}`);
}
export function validatePolicy(value) {
  object(value, ['version','filter','context','schedule','strategies','flow'], 'policy');
  if (value.version !== 4) throw new Error('T-HLD requires policy version 4');
  object(value.filter,['maxChars'],'filter'); integer(value.filter.maxChars,256,6000,'filter.maxChars');
  object(value.context,['recentEvidence','maxChars'],'context');
  integer(value.context.recentEvidence,1,12,'context.recentEvidence'); integer(value.context.maxChars,4000,16000,'context.maxChars');
  object(value.schedule,['stallSteps','maxAuxCalls','noProgressSteps'],'schedule');
  integer(value.schedule.stallSteps,2,5,'schedule.stallSteps');
  integer(value.schedule.maxAuxCalls,6,64,'schedule.maxAuxCalls');
  integer(value.schedule.noProgressSteps,6,24,'schedule.noProgressSteps');
  object(value.strategies,['planner','solver','monitor','critic'],'strategies');
  for (const text of Object.values(value.strategies)) if (typeof text !== 'string' || !text.trim() || text.length > 2000) throw new Error('Invalid strategy');
  object(value.flow,['initial','stalled','finish'],'flow');
  for(const [event,roles] of Object.entries(defaultPolicy().flow)) if(JSON.stringify(value.flow[event])!==JSON.stringify(roles)) throw new Error('Control flow is fixed; evolve strategies, filtering and bounded thresholds');
  return structuredClone(value);
}
function canonical(value) {
  if(Array.isArray(value)) return value.map(canonical);
  if(value && typeof value==='object') return Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])]));
  return value;
}
export function policyId(value) { return createHash('sha256').update(JSON.stringify(canonical(validatePolicy(value)))).digest('hex'); }
