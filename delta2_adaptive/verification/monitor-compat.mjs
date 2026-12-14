// Read a fixed, pre-existing Monitor-off trial snapshot. Do not run any tools.
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {isDeepStrictEqual as equal} from 'node:util';
import {gunzipSync} from 'node:zlib';
import {reviewTimingDecision as current} from '../src/review-timing.mjs';
const {reviewTimingDecision: frozen} = await import(pathToFileURL(process.argv[2]));
const cases = JSON.parse(gunzipSync(readFileSync(0)));
const fixed={version:2,stallThreshold:3};
const counters = [];
for (const trial of cases) {
  if (trial.skip) { counters.push({task:trial.task,skip:trial.skip}); continue; }
  let compared=0,oldVsNew=0,oldVsJournal=0,wrongFixedAction=0;
  let route=null;
  let rows=[],checks=new Map(),bindings=new Map();
  const receipts=new Map();
  for (const e of trial.events) {
    if (e.evidence) receipts.set(e.evidence.id,e.evidence);
    if (['semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'].includes(e.event)) {
      route=e.to??e.active; rows=[]; checks=new Map(); bindings=new Map();
    }
    if (e.event==='semantic_route_action' && e.route_id===route) bindings.set(e.callId,true);
    if (e.event==='semantic_route_observation' && e.route_id===route && bindings.delete(e.callId))
      rows.push(receipts.get(e.evidence_id));
    if (e.event==='delta_review_check_observed') checks.set(e.evidenceId,e.checks);
    if (e.event!=='delta_review_timing') continue;
    if (rows.some(r=>!r) || e.routeId!==route) throw Error('Missing recorded route or receipt: '+trial.task);
    const input = {route:e.routeDefinition, rows:rows.slice(-64).map(r=>checks.has(r.id)?{...r,reviewChecks:checks.get(r.id)}:r),
      actionsSinceReview:e.actionsSinceReview,window:e.window,unresolvedAction:e.unresolvedAction};
    const baseline=frozen({...input,policy:fixed}), candidate=current({...input,policy:fixed});
    compared++;
    oldVsNew+=!equal(baseline,candidate);
    oldVsJournal+=!Object.keys(baseline).every(k=>equal(baseline[k],e[k]));
    for (const blockedReviewAfter of [4,8]) {
      const adapted=current({...input,policy:{...fixed,version:3,blockedReviewAfter}});
      wrongFixedAction+=adapted.fixedAction!==baseline.action;
    }
  }
  counters.push({task:trial.task, journalSha256:trial.sha, compared, oldVsNew, oldVsJournal, wrongFixedAction});
}
console.log(JSON.stringify(counters,null,2));
