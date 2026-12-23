// Arm assignment belongs to the host. No task ID, grade or future receipt is
// available to the action selector. Keep the existing, metered R7 protocol.
import {createHash} from 'node:crypto';
import {describe} from '../Delta_R7/semantic.mjs';
import {choose as learned, propose as predict, receipt as observe, reconsider as review,
  concluded} from '../Delta_R7/explore.mjs';

export {concluded};

const repairing=s=>s.pendingRollback || s.submissionFailure || s.submissionMissing ||
  s.local?.remaining>0 || (s.delivery?.missing?.length>0 && s.critic?.rounds>0);

function defer(planner,reason) {
  const s=planner.state;
  // Emit each reason at most once. Never add notices to the solver context.
  const seen=s.r8Deferred??=[];
  if(seen.includes(reason))return;
  seen.push(reason);
  planner.event('r8_deferred',{reason,revision:s.revision,route:s.active});
}

export function choose(config,features) {
  if(!['appworld','swegym'].includes(config.domain) || config.at!=='context')
    throw Error('R8 needs a domain and a context decision point');
  if(config.arm==='learned')return learned(config,config.domain,features);
  if(!['continue','contrast','deepen'].includes(config.arm))
    throw Error('unregistered R8 action');
  if(config.arm==='continue')return {action:'continue',preference:{}};
  const rule={domain:config.domain,when:features,action:config.arm,preference:config.preference??{}};
  return learned({rules:[rule]},config.domain,features);
}

function currentProgress(ctx,state,last) {
  // Narrow test outcomes, fresh monitor evidence and an actual repeated output
  // are observable. An arbitrary edit or new read alone is not progress.
  if(ctx.features.progress!=='unknown')return 'receipt';
  const m=state.monitor;
  if(m && m.scope===state.scope && m.evidence_ids?.includes(last.id) &&
      last.semanticRoute===ctx.current.id && ['stalled','progress'].includes(m.verdict)){
    ctx.features.progress=m.verdict==='stalled'?'blocked':'advancing';
    return 'monitor';
  }
  return 'unknown';
}

export function decide(entry,config,atOpening) {
  if(!config || atOpening)return;
  const {state,planner,jobs}=entry.full,s=planner.state;
  if(s.r7 || !planner.active() || s.phase!=='solving')return;
  if(s.pending || s.protocolFailures || entry.policy?.state?.pending ||
     planner.pendingActions(jobs.active().length>0))return defer(planner,'native_pending');
  if(repairing(state))return defer(planner,'repair');
  const anchor='E'+(state.evidenceNext-1),last=state.evidence[anchor];
  if(!last?.semanticRoute || !last.executed || !last.complete || last.nativeToolError ||
     last.jobStage || last.aborted || last.timedOut || last.signal ||
     last.callId?.startsWith('kz-critic-') || last.callId?.startsWith('kz-rollback-'))
    return defer(planner,'no_route_receipt');
  if(!state.scope?.startsWith('sha256:') || last.after!==state.scope)
    return defer(planner,'unknown_workspace');
  if(!entry.full.memory?.state.items.length)return defer(planner,'no_memory');
  const ctx=describe(entry);
  if(!ctx.memories.length)return defer(planner,'no_applicable_or_recheck_memory');
  if(!ctx.observations.some(r=>r.id===anchor))return defer(planner,'missing_observation');
  const progressSource=currentProgress(ctx,state,last);
  // Digest the pre-action view only. This is not a workspace replay proof.
  const contextHash=createHash('sha256').update(JSON.stringify(
    [s.revision,state.scope,last.key,last.rawHashes,ctx])).digest('hex');
  const choice=choose(config,ctx.features);
  if(choice.preference.memory==='recheck')
    ctx.memories=ctx.memories.map(m=>({...m,decision:'recheck'}));
  const item={...choice,at:'context',arm:config.arm,generation:config.generation??null,
    route:s.active,revision:s.revision,anchor,contextHash,progressSource,features:ctx.features,
    observations:ctx.observations.map(x=>x.id),rival:ctx.rival?.id??null,
    memories:ctx.memories.map(({id,decision})=>({id,decision}))};
  // Continue consumes the same opportunity, including learned-policy fallback.
  s.r7={...item,scope:state.scope,stage:item.action==='continue'?'continue':'planning'};
  return {ctx,item};
}

export async function propose(entry,decision,ask,emit) {
  const q=entry.full.planner.state.r7;
  if(!decision || q?.stage!=='planning')return;
  const prompt=' Relate the current subgoal and unresolved premise to a supplied M ID. '
    +'Name that ID in memory and explain how its condition informs the two predictions. '
    +'For recheck, test the condition before relying on it. If no memory applies, report null and explain why. '
    +'Prefer a single observable check with a short literal locator. Use concise complete fields.';
  const message=await predict(entry,decision,(system,data)=>ask(system+prompt,data),emit);
  if(!message)return;
  const chosen=q.trial.memory;
  const m=decision.ctx.memories.find(x=>x.id===chosen?.id);
  emit('r8_memory_link',{anchor:q.anchor,route:q.route,revision:q.revision,
    memory:chosen,source_ids:m?.evidence_ids??[],basis:q.trial.basis,
    assessment:chosen?'cited':'not_cited'});
  return message;
}

export function receipt(s,binding,row,emit) {
  const q=s.r7;
  if(q?.stage!=='delivered')return;
  observe(s,binding,row,emit);
  if(q.stage==='unmatched' || q.stage==='workspace_changed')
    emit('r8_probe_expired',{anchor:q.anchor,reason:q.stage,revision:q.revision});
}

export function reconsider(entry,clock,background,emit) {
  const {state,planner}=entry.full;
  if(repairing(state))return;
  // Native pending replans retain priority. Do not turn a compulsory repair
  // or stagnation switch into a new experiment.
  if(planner.state.pending && planner.state.pending.kind!=='route_window')return;
  review(entry,clock,background,emit);
}
