// Only observations belonging to this revision may train the next choice.
// No tool access, grading data, task names, natural language memory or new roles.
import {digest} from './policy.mjs';

export const isRead = r => ['read','glob','grep'].includes(r.tool);
export const usable = r => r?.executed === true && r.complete === true && !r.nativeToolError && !r.jobStage &&
  !['job_output','job_list','job_kill','list_jobs','kill_job'].includes(r.tool);
export function project(r) {
  return {
    tool:r.tool, executed:r.executed, complete:r.complete, jobStage:r.jobStage,
    nativeToolError:r.nativeToolError, failure:r.failureObserved, checkStatus:r.checkStatus,
    known:[r.before,r.after].every(v=>typeof v==='string' && v.startsWith('sha256:')),
    changed:r.before!==r.after, scope:digest([r.before,r.after]), key:r.key?digest(r.key):null,
    result:digest([r.stdout,r.stderr,r.exitCode]), exitCode:r.exitCode
  };
}

function stable(r) {
  return usable(r) && r.known && !r.changed && r.key && !r.failure &&
    r.checkStatus!=='public_check_passed' && (r.exitCode==null || r.exitCode===0);
}

// Same predicate for a materialized offline fork and for live, completed observations.
export function advance(rule, {count,window,pending,rows}) {
  if (!rule || pending || count>=window || count<rule.span || rows.length!==count) return false;
  const tail=rows.slice(-rule.span);
  if (!rows.every(r=>stable(r) && r.scope===tail[0].scope && isRead(r))) return false;
  const ids=tail.map(r=>JSON.stringify([r.tool,r.key,r.result]));
  return new Set(ids).size<=rule.distinct && ids.slice(0,-1).includes(ids.at(-1));
}

// Compare only like situations. Unknown receipts, edits and public progress abstain.
function context(rows) {
  if (rows.length<4 || rows.some(r=>!usable(r) || !r.known || r.changed || r.scope!==rows[0].scope ||
      r.checkStatus==='public_check_passed' || ['edit','write'].includes(r.tool))) return null;
  if (rows.some(r=>r.failure || r.exitCode>0)) return 'diagnosis';
  return rows.filter(isRead).length*2>=rows.length ? 'inspection' : null;
}

const alternatives={
  stay:'Compare deepening the current hypothesis with switching. Prefer testing its next unresolved prediction if still plausible.',
  switch:'Compare the current route against a different premise or mechanism with a discriminating test. Prefer the alternative only if supported.'
};
const alarms=new Set(['monitor_stalled','failed_check_loop','repeated_observation_loop','repeated_failure_family']);
function feedback(turn,trigger) {
  if (!turn.executed || turn.invalid || !turn.rows.length) return 0;
  const lastPass=turn.rows.findLastIndex(r=>r.checkStatus==='public_check_passed');
  if (lastPass>=0 && turn.rows.slice(lastPass+1).every(r=>stable(r)&&isRead(r))) return 1;
  if (alarms.has(trigger.kind) && trigger.evidence_ids?.length &&
      trigger.evidence_ids.every(id=>turn.ids.includes(id))) return -1;
  // Opportunity cost, not a task failure. After an inspection decision, a
  // second full read-only window did not reach an experiment or an edit.
  // A planner can still justify further inspection. No forced switch.
  if (trigger.kind==='route_window' && turn.context==='inspection' &&
      turn.rows.length>=turn.window && turn.rows.every(r=>(isRead(r)||r.readOnlyShell) && stable(r) &&
        r.scope===turn.rows[0].scope)) return -1;
  return 0;
}

export class RouteEvolution {
  constructor(state,policy,emit,window=12) {
    this.state=state;
    this.policy=policy;
    this.emit=emit;
    this.window=window;
    if (state.policy && state.policy!==policy.id) throw Error('R5 policy changed on resume');
    state.policy=policy.id;
    state.scores??={};
  }
  selected(row) {
    const s=this.state, proposed=s.proposal;
    const action=row.from===row.to?'stay':'switch';
    const valid=row.source==='planner' && proposed?.revision===row.revision && proposed.from===row.from;
    const adopted=!!(valid && proposed.action && proposed.action===action);
    s.turn={revision:row.revision,route:row.to,context:valid?proposed.context:null,
      action:row.from? action:null,adopted,advanced:!!(valid && proposed.advanced),
      rows:[],ids:[],window:this.window,executed:false,invalid:false};
    s.proposal=null;
    this.emit('r5_selection',{revision:row.revision,route:row.to,source:row.source,action:s.turn.action,
      adopted,advanced:s.turn.advanced,context:s.turn.context,policy:this.policy.id});
  }
  receipt(binding,row) {
    const t=this.state.turn;
    if (!t || t.closed || binding.revision!==t.revision || binding.route!==t.route) return;
    if (!usable(row) || !row.id || t.ids.includes(row.id) || t.rows.length>=64) {t.invalid=true;return;}
    t.rows.push({...project(row),readOnlyShell:binding.reconnaissance===true && row.tool==='bash'});
    t.ids.push(row.id);
    if (!t.executed) {
      t.executed=true;
      this.emit('r5_executed',{revision:t.revision,route:t.route,adopted:t.adopted,advanced:t.advanced,
        callId:row.callId,evidence_id:row.id});
    }
  }
  shouldReview(count,window,pending) {
    const t=this.state.turn;
    return !this.state.advanced && t && !t.invalid && !t.closed &&
      advance(this.policy.rule,{rows:t.rows,count,window,pending});
  }
  // Close exactly once, at the start of an actual Planner request. A failed
  // proposal has no execution and cannot receive credit on its retry.
  review(trigger,revision,from,pending,advanced) {
    const s=this.state,t=s.turn;
    if (!t || t.revision!==revision || t.route!==from || t.closed) return trigger;
    t.closed=true;
    if (advanced) {
      s.advanced=true;
      this.emit('r5_review_advanced',{revision,route:from,count:t.rows.length,policy:this.policy.id});
    }
    if (pending || t.invalid) return trigger;
    const reward=feedback(t,trigger);
    if (t.context && reward) {
      const score=s.scores[t.context]??={stay:0,switch:0};
      (s.updated??={})[t.context]=revision;
      score[t.action]=Math.max(-3,Math.min(3,score[t.action]+reward));
      this.emit('r5_policy_update',{revision,context:t.context,action:t.action,reward,
        reason:reward>0?'public_check_passed':trigger.kind,scores:{...score}});
    }
    if (trigger.kind!=='route_window') return trigger;
    const key=context(t.rows);
    s.proposal={from,revision:revision+1,context:key,advanced};
    const scores=s.scores[key];
    // No preferences on ties or the first encounter. Hard replans never get a bias.
    if (!scores || scores.stay===scores.switch || s.lastAdvice?.[key]===s.updated[key]) return trigger;
    const action=scores.stay>scores.switch?'stay':'switch';
    s.proposal.action=action;
    (s.lastAdvice??={})[key]=s.updated[key];
    this.emit('r5_recommendation',{revision:revision+1,context:key,action,scores:{...scores}});
    return {...trigger,exploration_preference:{context:key,action,guidance:alternatives[action]}};
  }
  failed() {
    this.state.proposal=null;
    this.state.turn=null;
  }
}
