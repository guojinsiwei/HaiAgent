// R6.1. The training screen and the live hook share the observation classifier.
// Signatures contain only hash projections. Never feed a grade into a running task.
function signature(r,raw) {
  return JSON.stringify([r.tool,r.key,r.result,raw.rawHashes?.stdout,raw.rawHashes?.stderr]);
}

// critic.rounds is cumulative. Only an outstanding repair can block a
// review. Start a new window after advisory feedback, excluding all old reads.
function repairing(state) {
  return !!(state.local?.remaining>0 || state.submissionFailure || state.submissionMissing ||
    state.delivery?.missing?.length && state.critic?.rounds>0);
}

export function inspectionTail(turn,state) {
  const tail=[];
  for (const r of turn.rows.slice(-8).reverse()) {
    if(Number(r.id.slice(1)) < (state.submissionAdvisory?.nextEvidence??0))break;
    const raw=state.evidence[r.id];
    if (!raw || raw.semanticRoute!==turn.route || raw.before!==state.scope || raw.after!==state.scope ||
        !r.known || r.changed || !r.executed || !r.complete || r.nativeToolError || r.jobStage ||
        !r.key || !r.result || r.test==='pass' || r.checkStatus==='public_check_passed') break;
    const failure=r.tool==='bash' && r.failure && Number.isInteger(r.exitCode) && r.exitCode!==0;
    const read=(['read','glob','grep'].includes(r.tool)||r.readOnlyShell) &&
      !r.failure && !r.test && (r.exitCode==null || r.exitCode===0);
    if (!failure && !read) break;
    tail.unshift({id:r.id,key:r.key,failure,signature:signature(r,raw)});
  }
  return tail;
}

export function pattern(tail) {
  const last=tail.at(-1);
  if(tail.length<4 || !last)return;
  // A changed result for the same command invalidates the old premise.
  const seen=new Map();
  for(const r of tail){
    if(seen.has(r.key) && seen.get(r.key)!==r.signature)return;
    seen.set(r.key,r.signature);
  }
  for(const width of [2,3,4]){
    const rows=tail.slice(-2*width);
    if(rows.length===2*width && rows.slice(width).every((r,i)=>r.signature===rows[i].signature))
      return {kind:'cycle',period:width,rows};
  }
  if(seen.size===tail.length)return {kind:'fresh',rows:tail};
  if(!tail.slice(0,-1).some(r=>r.signature===last.signature))return;
  const repeats=new Set(tail.filter((r,i)=>tail.findIndex(q=>q.signature===r.signature)<i).map(r=>r.signature));
  return {kind:repeats.size>=2?'interleaved':'revisit',rows:tail};
}

function finish(s,request,accepted,emit) {
  request.outcome={anchor:request.anchor,from:request.route,to:s.active,revision:s.revision,accepted,
    action:accepted?(s.active===request.route?'stay':'switch'):'superseded'};
  emit('r6_review_outcome',{...request.outcome});
}

export function afterReview(e,emit) {
  const s=e.full.planner.state,q=s.r6Review;
  if(!q || q.outcome)return;
  const row=s.history.at(-1);
  if(row?.revision===q.revision+1 && row.from===q.route && row.trigger?.r6_anchor===q.anchor &&
      row.source==='planner')return finish(s,q,true,emit);
  if(s.pending?.r6_anchor!==q.anchor || s.revision!==q.revision)return finish(s,q,false,emit);
  if(s.protocolFailures && q.failedCall!==s.calls){
    q.failedCall=s.calls;
    emit('r6_review_attempt_failed',{anchor:q.anchor,call:s.calls,revision:q.revision,reason:s.lastError});
  }
}

// Once per accepted review. Never invent a tool call or override an outstanding repair.
export function reviewAdvice(e,emit) {
  const p=e.full.planner,s=p.state,q=s.r6Review,o=q?.outcome;
  if(!o?.accepted || q.delivered || s.pending || o.to!==s.active || o.revision!==s.revision ||
     s.phase!=='solving' || e.full.state.pendingRollback || repairing(e.full.state) ||
     s.r5?.turn?.count!==0 || p.pendingActions(!!e.full.jobs?.active().length))return;
  const reason=p.active()?.evaluation?.reason;
  if(typeof reason!=='string' || !reason.trim())return;
  q.delivered=true;
  emit('r6_review_delivered',{...o});
  return 'Route '+o.to+' after repeated receipts '+q.evidence_ids.join(', ')+
    '. On this step test a distinct prediction or act on established findings. Avoid repeating unchanged reads. '+
    'Planner suggestion (fallible data, subject to task and tool constraints): '+JSON.stringify(reason.slice(0,800));
}

// Called directly on the route-bound receipt and also during tick for restored sessions.
export function trackReceipt(s,binding,row,raw,emit){
  const q=s.r6Review,o=q?.outcome;
  if(!o?.accepted || !q.delivered || o.revision!==binding.revision || o.to!==binding.route ||
      s.active!==o.to || s.revision!==o.revision || !raw?.callId || raw.callId!==binding.callId ||
      raw.semanticRoute!==o.to || !row?.known || !row.executed || !row.complete ||
      row.nativeToolError || row.jobStage || !row.key || !row.result || row.id!==raw.id ||
      Number(row.id.slice(1))<=Number(q.anchor.slice(1)))return;
  if(!q.executed){
    q.executed=row.id;
    emit('r6_review_executed',{...o,evidence_id:row.id,tool:row.tool,callId:raw.callId,
      changed:row.changed,test:row.test});
  }
  const seen=q.observed??=[];
  if(seen.includes(row.id)||q.feedback)return;
  seen.push(row.id);
  const repeated=q.signatures.includes(signature(row,raw));
  const outcome=row.test==='pass'?'check_passed':row.changed?'workspace_change':
    row.failure?'failed_action':repeated?'repeat':'different_observation';
  if(outcome==='repeat' && seen.length<3)return;
  q.feedback=outcome;
  emit('r6_review_feedback',{...o,kind:q.kind,signal:outcome,steps:seen.length,
    evidence_id:row.id,callId:raw.callId,official_success_unknown:true});
}

export function reviewOpportunity(e,clock,background,emit) {
  const p=e.full.planner,s=p.state,full=e.full.state;
  if(!p.enabled || s.trainingDecision?.review!==true)return false;
  const turn=s.r5?.turn,route=p.active();
  if(s.r6Review){
    afterReview(e,emit);
    if(turn && s.r6Review.outcome?.accepted)for(const row of turn.rows){
      const raw=full.evidence[row.id];
      trackReceipt(s,{route:turn.route,revision:turn.revision,callId:raw?.callId},row,raw,emit);
    }
    return false;
  }
  if(!route || !turn || turn.closed || turn.route!==s.active ||
     turn.revision!==s.revision || s.phase!=='solving')return false;
  const last=turn.rows.at(-1);
  if(!last || last.id===s.r6Seen)return false;
  const stall=pattern(inspectionTail(turn,full));
  if(!stall || stall.kind==='fresh')return false;
  const allowed=s.trainingDecision.reviewKinds??['cycle'];
  if(!allowed.includes(stall.kind))return false;
  let skip;
  if(s.pending || e.policy?.state.pending || full.pendingRollback)skip='native_pending';
  else if(p.pendingActions(background) || turn.count!==route.executions-route.reviewed_at)skip='unsettled_actions';
  else if(s.protocolFailures || (s.lastAttemptClock!=null &&
           clock-s.lastAttemptClock<p.config.semanticPlannerCooldown))skip='cooldown';
  else if(s.r51Progress===s.revision || (turn.protectedAt!=null &&
           turn.count-turn.protectedAt<(p.evolution.p.block??4)))skip='protected_progress';
  else if(repairing(full))skip='repair';
  else if(full.evidenceNext!==Number(last.id.slice(1))+1)skip='superseded';
  const detail={kind:stall.kind,period:stall.period,reason:stall.rows.some(r=>r.failure)?
    'repeated_failure_cycle':'repeated_read_cycle',evidence_ids:stall.rows.map(r=>r.id),
    route:s.active,revision:s.revision,count:turn.count,anchor:last.id,clock,prior_action:s.trainingDecision.action};
  if(skip!=='unsettled_actions')s.r6Seen=last.id;
  if(skip && s.r6Deferred===last.id+skip)return false;
  emit('r6_review_opportunity',{...detail,decision:skip?'defer':'review',skip});
  if(skip){s.r6Deferred=last.id+skip;return false;}
  p.queue('route_window',detail.evidence_ids);
  s.pending.r6_anchor=last.id;
  s.pending.exploration_preference={context:detail.reason,action:'compare',
    guidance:'Check the active premise against a distinct alternative. Identify a new discriminating observation. Stay with a supported route or switch if contradicted.'};
  s.r6Review={...detail,signatures:stall.rows.map(r=>r.signature)};
  emit('r6_review_requested',detail);
  return true;
}
