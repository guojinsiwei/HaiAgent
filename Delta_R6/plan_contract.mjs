// Inline in the candidate's full-integration.mjs. The parent planner and
// ordinary planning requests keep their original protocol.
const R6_REVIEW_GUIDANCE = `
For this review use disposition "retain" or "retire" only. Omit undecided old routes from existing_evaluations. Cite IDs with contents in evidence or control_events. A list of known IDs alone gives no supporting observations. In the winning evaluation's reason, give the next concrete, discriminating action and the expected observation. If keeping the active route, explain how this step will resolve the uncertainty without repeating an unchanged action.`;

export function r6ContractEnabled(state) {
  return process.env.HLD_PLANNER_PROTOCOL === '3' && state.pending?.kind === 'route_window' &&
    !!state.pending.r6_anchor;
}

// An explicit deferral of an alternative is a non-vote for this round.
// Keep its historical record. Never let its score select a route, turn a
// defer into a positive recommendation, or drop an invalid citation.
export function r6AcceptPlan(planner, answer, supplied, clock, emit) {
  const s = planner.state, anchor = s.pending?.r6_anchor;
  if (!r6ContractEnabled(s)) throw Error('R6 contract requires an anchored v3 review');
  const deferred = [];
  try {
    const checkRefs = obj => {
      if (obj && Object.hasOwn(obj, 'evidence_ids') &&
          (!Array.isArray(obj.evidence_ids) || !obj.evidence_ids.every(id =>
            typeof id === 'string' && Object.hasOwn(supplied,id))))
        throw Error('R6 review cites an unavailable observation or control');
    };
    checkRefs(answer);
    for (const r of answer?.new_routes ?? []) {
      checkRefs(r);
      checkRefs(r?.evaluation);
    }
    const old = answer?.existing_evaluations;
    for (const [id, vote] of Object.entries(old ?? {})) {
      checkRefs(vote);
      if (vote?.disposition !== 'defer') continue;
      if (id === s.active || id === answer.selected_route_id ||
          !s.routes.some(r => r.id === id && r.status === 'ready') ||
          !Number.isFinite(vote.suitability) || vote.suitability < 0 || vote.suitability > 1 ||
          typeof vote.reason !== 'string' || !vote.reason.trim() || vote.reason.includes('\0') ||
          !Array.isArray(vote.evidence_ids))
        throw Error('R6 review cannot defer an active, unknown or malformed alternative');
      deferred.push(id);
    }
    if (deferred.length) {
      const votes = {...old};
      for (const id of deferred) delete votes[id];
      answer = {...answer, existing_evaluations:votes};
    }
    // V3 carries omitted routes as history, excludes them from selection,
    // and atomically checks the winner, evidence, contrast and route fields.
    planner.accept(answer, supplied, clock);
  } catch (error) {
    emit('r6_plan_contract', {anchor, status:'rejected', error:error.message});
    throw error;
  }
  emit('r6_plan_contract', {anchor, status:'accepted', deferred, to:s.active, revision:s.revision});
}
