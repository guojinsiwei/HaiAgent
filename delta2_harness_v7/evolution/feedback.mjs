import assert from 'node:assert/strict';
import {digest} from '../src/policy.mjs';

// Only admitted, matched full runs can enter the outer acceptance test.
// Rejected trials still provide information for the next proposal.
function totals(pairs) {
  const s={gains:0,losses:0,common:0,saved:0,commonSaved:0};
  for(const {before:a,after:b} of pairs){
    s.gains+=Number(b.score>a.score);
    s.losses+=Number(b.score<a.score);
    s.saved+=a.tokens-b.tokens;
    if(a.score && b.score){s.common++;s.commonSaved+=a.tokens-b.tokens;}
  }
  return s;
}
function improves({gains,losses,saved,commonSaved}) {
  return !losses && (gains>0 || (saved>0 && commonSaved>0));
}
export function assess(pairs) {
  assert.ok(pairs.length && new Set(pairs.map(x=>x.task)).size===pairs.length,'Missing or reused tasks');
  for(const p of pairs)for(const r of [p.before,p.after])
    assert.ok([0,1].includes(r.score) && Number.isSafeInteger(r.tokens) && r.tokens>0,'Invalid score or usage');
  const changed=pairs.filter(p=>p.interventions.length);
  const all=totals(pairs), exercised=totals(changed);
  const fragile=changed.filter(p=>!improves(totals(changed.filter(q=>q!==p)))).map(p=>p.task);
  const reasons=[];
  if(all.losses)reasons.push('lost_pass');
  if(!improves(all))reasons.push('no_overall_gain');
  if(changed.length<2)reasons.push('insufficient_executions');
  if(!improves(exercised))reasons.push('no_gain_on_exercised_tasks');
  if(fragile.length)reasons.push('unstable_leave_one_out');
  return {promote:!reasons.length,reasons,all,exercised,changed:changed.map(p=>p.task),fragile};
}

// One preference at the first confirmed action difference per pair. This is
// a training target, not a claim about the causal effect of a single call.
function observedPreference(pair) {
  const d=pair.interventions[0];
  if(!d)return;
  const {before:a,after:b}=pair;
  if(a.score===b.score && (!a.score || a.tokens===b.tokens))return;
  const better=a.score!==b.score?b.score>a.score:b.tokens<a.tokens;
  return {features:d.features,preferred:better?d.action:d.baseline};
}

// Look for *subsequent* evidence of an unresolved premise. Such labels
// can generate a challenger, never an approval. Both states must have
// been recorded by the incumbent before seeing the next task's result.
function* residuals(points) {
  const used=new Set();
  for(let i=1;i<points.length;i++) {
    const a=points[i-1], b=points[i], x=a.features, y=b.features;
    if(a.routeId!==b.routeId || y.progress || x.progress || a.action!=='continue' ||
       a.revision!==b.revision || x.history!==y.history || used.has(a.revision))continue;
    const repeated=x.history && x.pages===y.pages && y.repeats>x.repeats && a.clock===b.clock;
    const stuck=!x.history && b.clock>a.clock && y.edits===x.edits &&
      ((x.failures>0 && y.failures>x.failures) ||
       (x.reinspections>=2 && y.reinspections>x.reinspections && y.checks===x.checks));
    if(!repeated && !stuck)continue;
    used.add(a.revision);
    yield {features:x,preferred:repeated?'contrast':x.alternatives?'revisit':'compare'};
  }
}

export function learnFeedback(pairs) {
  const samples=[];
  for(const pair of pairs) {
    const task=digest(pair.task), preference=observedPreference(pair);
    if(preference)samples.push({task,...preference,weight:4});
    // A stalled comparison on a losing or jointly failed task can suggest
    // backing off. It cannot earn promotion or override a direct preference.
    const stalled=pair.followUps?.find(e=>e.repeated>0);
    if(stalled && !pair.after.score && !preference)
      samples.push({task,features:stalled.features,preferred:stalled.baseline,weight:1});
    for (const residual of residuals(pair.incumbentOpportunities)) {
      if(stalled && !pair.after.score && !preference && digest(stalled.features)===digest(residual.features))continue;
      if(preference && digest(preference.features)===digest(residual.features))continue;
      samples.push({task,...residual,weight:1});
    }
  }
  return samples;
}
