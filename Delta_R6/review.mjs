// Called after the native tick. Only closed-loop observations from this
// revision count. A repeated command with a new result is a new observation.
function r6Stall(turn, state) {
  const tail = [];
  for (const r of turn.rows.slice(-6).reverse()) {
    const raw = state.evidence[r.id];
    if (!raw || raw.semanticRoute !== turn.route || raw.after !== state.scope ||
        !r.known || r.changed || !r.executed || !r.complete || r.nativeToolError ||
        r.jobStage || !r.key || !r.result || r.test === 'pass' ||
        r.checkStatus === 'public_check_passed') break;
    const failure = r.tool === 'bash' && r.failure && Number.isInteger(r.exitCode) && r.exitCode !== 0;
    const read = (['read','glob','grep'].includes(r.tool) || r.readOnlyShell) &&
      !r.failure && !r.test && (r.exitCode == null || r.exitCode === 0);
    if (!failure && !read) break;
    tail.unshift({id:r.id, failure, result:r.result,
      // Include raw stream hashes when available so clipped output cannot fake a repeat.
      signature:JSON.stringify([r.tool,r.key,r.result,raw.rawHashes?.stdout,raw.rawHashes?.stderr])});
  }
  // Detect AB-AB and ABC-ABC before a full 12-action review. Native alarms
  // already handle three consecutive identical observations.
  for (const width of [2,3]) {
    const rows = tail.slice(-2 * width);
    if (rows.length !== 2 * width ||
        !rows.slice(width).every((r,i) => r.signature === rows[i].signature)) continue;
    return {reason:rows.some(r => r.failure) ? 'repeated_failure_cycle' : 'repeated_read_cycle',
      evidence_ids:rows.map(r => r.id), period:width};
  }
  return null;
}

export function reviewOpportunity(e, clock, background, emit) {
  const p = e.full.planner, s = p.state, full = e.full.state;
  if (!p.enabled || s.trainingDecision?.review !== true) return false;
  const turn = s.r5?.turn, route = p.active();
  if (!route || !turn || turn.closed || turn.route !== s.active ||
      turn.revision !== s.revision || s.phase !== 'solving') return false;
  const request = s.r6Review;
  if (request) {
    // A selected route and a route actually acted on are different endpoints.
    const result = request.outcome, row = turn.rows[0];
    if (result?.accepted && result.revision === turn.revision && result.to === turn.route &&
        row && !request.executed) {
      request.executed = row.id;
      emit('r6_review_executed',{...result, evidence_id:row.id, tool:row.tool,
        callId:full.evidence[row.id]?.callId, changed:row.changed, test:row.test});
    }
    return false;
  }
  const last = turn.rows.at(-1);
  if (!last || s.r6Seen === last.id) return false;
  s.r6Seen = last.id;
  const stall = r6Stall(turn,full);
  if (!stall) return false;
  const detail = {...stall, route:s.active, revision:s.revision, count:turn.count,
    anchor:last.id, clock, prior_action:s.trainingDecision.action};
  let skip;
  if (s.pending || e.policy?.state.pending || full.pendingRollback) skip = 'native_pending';
  else if (p.pendingActions(background) || turn.count !== route.executions-route.reviewed_at)
    skip = 'unsettled_actions';
  else if (s.protocolFailures || (s.lastAttemptClock !== null &&
           clock-s.lastAttemptClock < p.config.semanticPlannerCooldown)) skip = 'cooldown';
  else if (s.r51Progress === s.revision || (turn.protectedAt != null &&
           turn.count-turn.protectedAt < (p.evolution.p.block ?? 4))) skip = 'protected_progress';
  else if (full.local?.remaining > 0 || full.critic?.rounds > 0) skip = 'repair';
  else if (full.evidenceNext !== Number(last.id.slice(1))+1) skip = 'superseded';
  emit('r6_review_opportunity',{...detail,decision:skip ? 'defer' : 'review',skip});
  if (skip) return false;
  // Reuse the periodic review protocol. A planner may retain its current
  // route. A dedicated stagnation trigger would force a switch in accept().
  p.queue('route_window',stall.evidence_ids);
  s.pending.r6_anchor = last.id;
  s.pending.exploration_preference = {context:stall.reason,action:'compare',
    guidance:'Compare the repeated observations with the active premise and a distinct alternative. Retain a supported route with a concrete new step, or change direction if the evidence warrants it.'};
  s.r6Review = detail;
  emit('r6_review_requested',{...detail});
  return true;
}

export function afterReview(e, emit) {
  const s = e.full.planner.state, request = s.r6Review;
  if (!request || request.outcome) return;
  const row = s.history.at(-1);
  const accepted = row?.revision === request.revision+1 && row.from === request.route &&
    row.trigger?.r6_anchor === request.anchor && row.source === 'planner';
  if (!accepted && !s.protocolFailures && s.revision === request.revision) return;
  const outcome = {anchor:request.anchor,from:request.route,revision:s.revision,
    to:s.active,accepted,action:accepted ? (s.active === request.route ? 'stay' : 'switch') : 'unavailable'};
  request.outcome = outcome;
  emit('r6_review_outcome',{...outcome});
}
