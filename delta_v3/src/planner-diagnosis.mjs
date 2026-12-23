// A route review is one planner response. Diagnostic hints are never tool calls,
// proof of completion or permission to override route eligibility.
const DIAGNOSIS = `
Include this additional top-level field in the SAME planning JSON:
"diagnosis":{"verdict":"progress|stalled|contradicted|unknown","hypothesis":"working explanation","check":"one cheap discriminating next action and observable outcome","difference":"which premise or decision would change","evidence_ids":["E1"]}
Review the latest change against the current public goal before scoring routes. Compare a plausible competing cause when stalled or contradicted. Align the check with your highest ranked eligible route. Cite only keys shown in evidence or control_events. A refusal never proves execution. Repeated reads alone need not imply stagnation. For initial or uncertain states use unknown. If progressing, keep useful work and name the next unmet requirement. No extra audit pass or rerun of a settled check. Keep each phrase short.`;

export function needsDiagnosis(trigger, alarm) {
  return Boolean(alarm || !['initial','route_window'].includes(trigger.kind) ||
    ['repeated_failure','unresolved_diagnostic','route_condition_refuted'].includes(trigger.reason));
}
export function reviewInstruction(trigger, alarm) {
  if (!needsDiagnosis(trigger,alarm))
    return '\nNo separate diagnosis needed on a productive route. Keep it if suitable. If evidence now contradicts it, explain the changed premise and first distinguishing check in the plan.';
  return DIAGNOSIS + '\nChoose whether to continue, test a discriminating premise, or switch. A weak alarm alone never forces a switch. Follow route eligibility constraints on confirmed loops.';
}

const text = (s, n = 200) => typeof s === 'string' ? s.trim().replace(/\s+/gu,' ').slice(0,n) : '';
const verdicts = new Set(['progress','stalled','contradicted','unknown']);
export function diagnosis(value, route, context) {
  const ids = value?.evidence_ids;
  const verdict = value?.verdict;
  const hypothesis = text(value?.hypothesis), check = text(value?.check, 320), difference = text(value?.difference);
  if (verdicts.has(verdict) && hypothesis && check && difference &&
      Array.isArray(ids) && ids.length <= 8 && new Set(ids).size === ids.length &&
      ids.every(id => typeof id === 'string' && (Object.hasOwn(context.evidence,id) || Object.hasOwn(context.control_events,id))) &&
      (verdict === 'unknown' || ids.some(id => Object.hasOwn(context.evidence,id) && context.evidence[id].complete))) {
    return {origin:'explicit',verdict,hypothesis,check,difference,evidence_ids:ids};
  }
  // Preserve an otherwise valid route, but never launder invalid citations.
  return {origin:'fallback',verdict:'unknown',hypothesis:text(route.hypothesis),
    check:text(route.steps[0],320),difference:text(route.abandon_when),evidence_ids:[]};
}

// Fold recent alarms into existing windows. A long read-only stretch alone
// cannot bring a review forward. A higher-priority trigger always wins.
export function plannerAlert(planner, advisory, state, clock) {
  advisory.sync(state.scope);
  const alarm = advisory.state.pending;
  if (!alarm) return null;
  if (planner.active() && !planner.state.pending && alarm.trigger !== 'extended_diagnosis' &&
      (state.earlyReviews ?? 0) < advisory.config.maxAdvisorCalls &&
      clock - (state.lastEarlyReview ?? -Infinity) >= advisory.config.advisorCooldownTools &&
      clock - (planner.state.lastAttemptClock ?? -Infinity) >= planner.config.semanticPlannerCooldown) {
    planner.queue('route_window',alarm.evidence_ids);
    if (planner.state.pending) planner.state.pending.alertOnly = true;
  }
  return alarm;
}
