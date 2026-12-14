import {digest} from './policy.mjs';
import {reviewTimingDecision} from './review-timing.mjs';
import {historySignal,reviewScope} from './history-review.mjs';
import {decide,featuresFor} from './evolved-policy.mjs';

// Operates only on an unconsumed ordinary planning opportunity. The hard
// failure, completion and recovery paths never delegate to an evolved rule.
export function applyEvolution(planner,{clock,scope,tools,evidence}) {
  const s=planner.state, route=planner.active(), t=s.timing;
  if(!planner.enabled || planner.reviewPolicy?.version!==8 || !route || !t ||
    !reviewScope(scope) || Object.values(s.bindings).some(
      b=>b.route===route.id && b.revision===s.revision))return;
  const actions=route.executions-route.reviewed_at, window=planner.config.semanticRouteWindow;
  const pages=t.pages, last=pages?.at(-1);
  const native=planner.nativeOpportunity;
  planner.nativeOpportunity=null;
  const alternatives=s.routes.filter(r=>r.id!==route.id && r.status==='ready' && r.evaluation?.disposition!=='retire');
  const prior=alternatives.sort((a,b)=>(b.evaluation?.suitability??0)-(a.evaluation?.suitability??0) ||
    Number(!!a.visited)-Number(!!b.visited))[0];
  let signal={},rows=[],history=null,ids;
  if(last && last.tools===tools) {
    if(s.pending || last.scope!==scope || actions>=window || t.lastReadTool===tools ||
      (s.lastHistoryReviewClock!=null && clock-s.lastHistoryReviewClock<planner.config.semanticPlannerCooldown) ||
      !planner.cooledDown(clock,new Set(pages.map(p=>p.request)).size))return;
    history=historySignal(pages,2);
    if(!history)return;
    // The archived diagnostic corpus has page identities only. At runtime
    // carry the native progress and public checks through metadata turns.
    if(actions && evidence) {
      rows=t.receipts.map(id=>evidence[id] && (t.checks?.[id]
        ? {...evidence[id],reviewChecks:t.checks[id]} : evidence[id]));
      if(rows.length+(t.gaps??0)!==actions || rows.at(-1)?.after!==scope || rows.some(r=>
        !r?.executed || !r.complete || r.nativeToolError || r.aborted || r.timedOut ||
        (r.jobStage && r.jobStage!=='final')))return;
      signal=reviewTimingDecision({policy:planner.reviewPolicy,route,rows,actionsSinceReview:actions,window});
      if(signal.action==='review')return;
    }
    t.lastReadTool=tools;
    ids=[...new Set(history.pages.map(p=>p.id))];
  } else {
    if(!native || !planner.cooledDown(clock))return;
    ({signal,rows}=native);
    // Batch dispatches may cross the normal horizon. Optional comparisons
    // can replace a scheduled review, never suppress it on partial inputs.
    const scheduled=actions>=window && signal.action==='review';
    if(!rows.length || rows.length+(t.gaps??0)!==actions || rows.at(-1).after!==scope ||
      rows.some(r=>r.aborted || r.timedOut || (r.jobStage && r.jobStage!=='final')))return;
    if(!scheduled && ((t.gaps??0) || !scope.startsWith('sha256:') ||
      rows.some(r=>!r.executed || !r.complete || r.nativeToolError)))return;
    if(s.pending && (s.pending.kind!=='route_window' || !t.ownsPending || s.pending.delta2Followup))return;
    // An accelerated review for a concrete alarm cannot be cancelled. Progress
    // that already earned a v2 deferral must also remain protected.
    if(signal.reason!=='native_window' || Boolean(s.pending)!==(signal.action==='review'))return;
    ids=rows.slice(-6).map(r=>r.id);
  }
  const features=featuresFor({actions,window,signal,rows,history,alternatives:alternatives.length,priorSwitches:s.switches});
  const baseline=features.baselineReview?'review':'continue';
  const {action,ruleIndex}=decide(planner.reviewPolicy,features);
  if(action==='continue' && features.baselineReview &&
     (!scope.startsWith('sha256:') || t.gaps || actions!==window || rows.some(r=>!r.executed || !r.complete || r.nativeToolError)))return;
  const decisionId=digest([s.active,s.revision,clock,tools,ids,features,scope]);
  planner.event('harness_decision',{decisionId,revision:s.revision,routeId:s.active,policyId:planner.reviewPolicyId,
    action,baseline,features,ruleIndex,clock,tools,scope,evidenceIds:ids});
  if(action==='continue') {
    if(s.pending) {
      // The next native action is beyond the deferrable window and is
      // reviewed normally. A metadata-only loop remains detectable too.
      s.pending=null;
      t.ownsPending=false;
      t.deferredAt=tools;
    }
    return;
  }
  if(!s.pending)planner.queue('route_window',ids);
  s.pending.evolution={decisionId,action};
  if(features.periodic && ['revisit','compare'].includes(action)) {
    s.pending.windowSignals={repeatedReads:features.windowReads,failedActions:features.windowFailures,
      actions,knownWorkspace:scope.startsWith('sha256:')};
  }
  if(history)s.pending.history=history;
  if(action==='revisit')s.pending.revisitId=prior.id;
}

export function plannerGuidance(trigger) {
  const action=trigger?.evolution?.action;
  const context=trigger?.windowSignals ?
    '\nThis is the scheduled review. Use windowSignals to explain which assumption is unresolved. A failed action or repeated read alone does not refute the route. Unknown workspace state cannot establish unchanged files.' : '';
  const test=context+' Start reason with one inexpensive, task-native check or edit that discriminates the two premises. Specify which outcome would change your choice. Do not spend the next turn rereading the same page.';
  if(action==='compare')return '\nPropose at least one genuinely new route. Explicitly evaluate the current route and the new alternative against the same unresolved requirement. Retaining the current route is allowed.'+test;
  if(action==='revisit')return '\nRe-evaluate retained route '+trigger.revisitId+' and the active route explicitly with current observations. Score both even if the active route remains viable. Either may be retained.'+test;
  return '';
}

// A simple successful Planner reply does not establish that the requested
// comparison took place. Require explicit scores for each involved route.
export function validateExploration(answer,state) {
  const {evolution,revisitId}=state.pending??{};
  if(!['compare','revisit'].includes(evolution?.action))return;
  const current=id=>answer?.evaluations?.some(e=>e.route_id===id && e.assessment_source!=='carried_history');
  if(!current(state.active) || (evolution.action==='compare'
      ? !answer.routes?.length || !answer.routes.some(r=>current(r.id))
      : !current(revisitId)))
    throw Error('Missing explicit evaluations for requested semantic comparison');
}
