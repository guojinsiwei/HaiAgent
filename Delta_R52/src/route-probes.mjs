// The planner owns macro routes. These choices concern the next experiment on
// the active route and never grant completion, new tool permissions or retries.
import {isRead,usable} from './route-observation.mjs';

export const read=r=>usable(r) && isRead(r) && r.key && r.known && !r.changed && !r.failure &&
  r.checkStatus!=='public_check_passed' && !r.test && (r.exitCode==null || r.exitCode===0);
export function scan(rows) {
  let i=rows.length;
  while(i>0 && read(rows[i-1]) && rows[i-1].scope===rows.at(-1).scope)i--;
  return rows.slice(i);
}
export const edit=r=>['edit','write'].includes(r.tool) && r.changed && !r.failure;
// Estimate the cadence of moving from inspection to a different tool mode.
// A shell action need not be a test. This never gives a route success credit.
export const transition=r=>usable(r) && r.known &&
  (['edit','write'].includes(r.tool) || (r.tool==='bash' && !isRead(r)));
export function novel(rows,block) {
  const seen=new Set(rows.slice(0,-block).map(r=>r.result));
  // Changed bytes do not prove progress. They do preclude a duplicate-output penalty.
  return rows.slice(-block).some(r=>!seen.has(r.result));
}

const hints={
  distinguish:'If the next premise is still unclear, prefer a small public observation on which the active and alternative explanations predict different results. Keep useful new information. Implement directly if the distinction is settled.',
  falsify:'A local pass still fits more than one explanation. If a public requirement remains ambiguous, vary one input that separates the active explanation from a plausible alternative. Check the actual observable, including a required absence. Skip redundant checks.',
  transfer:'The same check recovered after an edit. Keep the repair. If another documented use exercises the same mechanism, verify its distinct prediction rather than repeating the recovered case. Do not invent extra requirements.',
  expose:'For the open review gap, make the disputed behavior directly observable in one reproducible check. Include the actual result and the task-derived expectation. A passing wrapper may hide the inner result. If already observed, identify the exact command and output.',
  ground:'Revisit the open question against the original public wording. Separate required behavior from historical background and unavailable assumptions. Use a direct current observation where possible and state any remaining uncertainty. Do not repeat an unavailable check.'
};
export function probeText(probe,planner) {
  const other=planner.state.routes.filter(r=>r.id!==probe.route && r.status==='ready')
    .sort((a,b)=>(b.evaluation?.suitability??0)-(a.evaluation?.suitability??0))[0];
  const compare=['distinguish','falsify'].includes(probe.action) && other ? ' Compare '+other.id+' if relevant.' : '';
  return 'Optional exploration for this step on '+probe.route+'. '+hints[probe.action]+compare;
}

// A task-local horizon is updated only by a complete transition following
// same-scope reads, never by the number of arbitrary terminal commands.
export function learnSpan(s,prior,rows,r,emit) {
  const tail=scan(rows);
  if(!transition(r) || tail.length<2 || !r.before || tail.at(-1).after!==r.before)return;
  const observed=Math.max(prior.min,Math.min(prior.max,tail.length+1));
  const old=s.span??prior.span;
  const span=Math.max(prior.min,Math.min(prior.max,old+Math.sign(observed-old)));
  s.span=span;
  emit('r52_span_observation',{from:tail[0].id,to:r.id,reads:tail.length,previous:old,span,
    changed:old!==span,signal:r.test?'test':r.tool});
}

export function takeProbe(s,p,{pending=false,review=false,followup=false,checks=0}={},emit) {
  const t=s.turn;
  if(p.learning===false || pending || !t || t.closed || !t.executed || !t.rows.length || t.probe)return;
  const last=t.rows.at(-1);
  if(!last.known || !usable(last))return;
  const used=s.probes??={};
  let kind,action;
  if(review){
    if(!followup || used.followup)return;
    kind='followup';action=checks?'expose':'ground';
  }else if(t.green && !used.check && t.green.id===last.id){
    kind='check';action=t.green.credit?.preference>0?'transfer':'falsify';
  }else if(!used.inspection && (t.protectedAt==null || t.count-t.protectedAt>=p.block)){
    const reads=scan(t.rows);
    if(reads.length<(s.span??p.inspection.span) || !novel(reads,p.block))return;
    kind='inspection';action='distinguish';
  }else return;
  const probe={kind,action,revision:t.revision,route:t.route,anchor:last.id,
    span:s.span??p.inspection.span,prior:p.inspection.span,
    credit:kind==='check'?t.green.credit?.trial??null:null};
  used[kind]=true;
  t.probe=probe;
  emit('r52_probe',probe);
  return probe;
}
