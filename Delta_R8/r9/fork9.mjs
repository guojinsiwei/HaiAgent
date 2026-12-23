// Run only once, immediately before a normal Solver step. Clean replicas of
// all arms compare the entire decision view, not just the first plan.
import {createHash} from 'node:crypto';
import {describe} from './semantic.mjs';
const hash=x=>createHash('sha256').update(typeof x==='string'?x:JSON.stringify(x)).digest('hex');
const seen=new WeakSet();
const directions={
  deepen:'Stay focused on the present approach. Use the current subgoal, relevant local experience and recent receipts to isolate its most uncertain premise. Choose a concrete next check or implementation step that resolves it. Avoid repeating settled work. Retain the approach if it remains viable.',
  contrast:'Compare the present approach with a genuinely different hypothesis, mechanism or target. If there is no viable alternative yet, formulate one using the current subgoal, recent receipts and applicable experience. Evaluate both and commit to the better route, specifying a distinguishing next step. Keep a working approach if the alternative is weaker.'
};
function require9(ok,reason){if(!ok)throw Error('fork9_'+reason);}
export function branch9(entry,config,clock,background,emit){
  if(!config || seen.has(entry))return;
  const {state:s,planner:p}=entry.full,z=p.state,cut=config.cut;
  if(s.usage.requests<cut.at)return;
  require9(s.usage.requests===cut.at && s.scope===cut.scope && !background,'scope');
  require9(p.active() && z.phase==='solving' && !z.pending && !p.pendingActions(background)
    && !entry.policy.state.pending && !z.protocolFailures && !s.pendingRollback && !s.submissionFailure
    && !s.submissionMissing && !(s.local?.remaining>0),'busy');
  require9(z.lastAttemptClock===null||clock-z.lastAttemptClock>=p.config.semanticPlannerCooldown,'cooldown');
  const rows=Object.values(s.evidence),last=rows.at(-1);
  require9(last?.id===cut.anchor && last.semanticRoute===z.active && last.after===s.scope &&
           rows.every(r=>r.before===s.scope&&r.after===s.scope&&!r.jobStage&&r.executed),'history');
  const ctx=describe(entry);
  const features={...ctx.features};
  const recent=rows.slice(-cut.actions);
  require9(recent.length>=3&&recent.every(r=>r.semanticRoute===z.active&&['read','glob','grep'].includes(r.tool)),'route');
  const repeat=recent.some(r=>r.repeatedObservationOf || r.identicalReceipt?.count>1) ||
    new Set(recent.map(r=>r.key)).size<recent.length;
  const miss=recent.slice(-4).some(r=>r.noMatch||r.nativeToolError||r.failureObserved);
  if(features.progress==='unknown' && (repeat||miss))features.progress='blocked';
  const observations=recent.map(r=>({id:r.id,tool:r.tool,callId:r.callId,key:r.key,
    command:hash(r.command),stdout:hash(r.stdout),stderr:hash(r.stderr),complete:r.complete,error:r.nativeToolError}));
  const view={task:hash(s.taskGoal),scope:s.scope,anchor:last.id,revision:z.revision,active:z.active,clock,
    history:hash([z.routes,z.taskModel,z.history]),context:hash(ctx),memories:hash(ctx.memories),
    goals:hash(entry.full.goals.view()),observations:hash(observations),tail:cut.sha,features};
  const opening=hash(view);
  require9(!config.expected || config.expected===opening,'mismatch');
  require9(['continue','deepen','contrast'].includes(config.action),'action');
  seen.add(entry);
  emit('fork9_ready',{view,opening,action:config.action});
  if(config.action==='continue')return;
  p.queue('route_window',recent.slice(-6).map(r=>r.id));
  require9(p.due(clock) && z.pending?.kind==='route_window','not_due');
  const detail={action:config.action,opening,focus:directions[config.action],current:ctx.current,
       rival:ctx.rival??null,subgoal:ctx.subgoal,progress:features.progress,
       applicable_experience:ctx.memories.slice(0,3),receipts:ctx.observations};
  emit('fork9_review',{action:config.action,opening,from:z.active,revision:z.revision});
  return detail;
}
