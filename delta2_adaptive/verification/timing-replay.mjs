// Input is the stream from timing-replay-export.py. Never write raw events.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';
import {reviewTimingDecision} from '../src/review-timing.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const thresholds = [2, 3, 5];
const compareRoutes = process.argv.includes('--routes');
const variants = (compareRoutes ? [1, 2] : [1]).flatMap(version =>
  thresholds.map(stallThreshold => ({key:compareRoutes ? 'v'+version+'-'+stallThreshold : String(stallThreshold),
    policy:{version,stallThreshold}})));
function counters() {
  return {matchedContinues:0, matchedReviews:0, earlierReview:0, deferredReview:0};
}

function replay(trial) {
  const receipts = new Map(), bindings = new Map();
  if (compareRoutes && !trial.hasRouteDefinitions) throw Error('Route-mode replay requires the contemporaneous route export');
  const results = Object.fromEntries(variants.map(v => [v.key, counters()]));
  const examples = [];
  const paired = Object.fromEntries(thresholds.map(n=>[n,{points:0,differences:0}]));
  let route, definition, revision = 0, actions = 0, pending, rows = [], previousKey;
  let definedPoints=0, definedWindows=0;
  let opportunities = 0, nativeMismatches = 0, protectedTriggers = 0;
  // Censor each candidate at its first difference within an observed route
  // interval. At the next real review, start a new independent prefix.
  const diverged = new Set();
  function reset(id) {
    route = id; actions = 0; rows = []; previousKey = null; pending = null;
    diverged.clear();
    bindings.clear();
  }
  function compare(nativeAction) {
    if (!route || !actions) return;
    const unresolvedAction = bindings.size > 0;
    const key = [revision, actions, rows.at(-1)?.id, unresolvedAction, nativeAction].join('/');
    if (key === previousKey) return;
    previousKey = key;
    const state = {rows, route:definition, window:trial.window, actionsSinceReview:actions, unresolvedAction};
    // Limit diagnostics to prefixes at which the historic and recomputed
    // native clocks agree. Other hooks can stop or delay a planner call.
    if (reviewTimingDecision({...state, policy:null}).action !== nativeAction) {
      nativeMismatches++; return;
    }
    opportunities++;
    if (definition) { definedPoints++; if (nativeAction==='review') definedWindows++; }
    const decisions = {};
    for (const {key,policy} of variants) {
      if (diverged.has(key)) continue;
      const decision = reviewTimingDecision({...state, policy});
      decisions[key] = decision;
      const changed = decision.action !== nativeAction;
      const bucket = changed ? (nativeAction === 'review' ? 'deferredReview' : 'earlierReview')
                             : (nativeAction === 'review' ? 'matchedReviews' : 'matchedContinues');
      results[key][bucket]++;
      if (changed) {
        diverged.add(key);
        examples.push({threshold:policy.stallThreshold,...(compareRoutes && {version:policy.version}),
          route,revision,actions,bucket,
          reason:decision.reason,evidenceIds:decision.evidenceIds});
      }
    }
    if (compareRoutes) for (const n of thresholds) {
      const legacy=decisions['v1-'+n], candidate=decisions['v2-'+n];
      if (!legacy || !candidate) continue;
      paired[n].points++;
      if (candidate.action !== legacy.action) paired[n].differences++;
    }
  }
  for (const e of trial.events) {
    if (['semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'].includes(e.event))
      definition=undefined;
    if (e.routeDefinition) definition=e.routeDefinition;
    switch (e.event) {
      case 'outcome':
      case 'background_job_evidence':
        if (e.evidence?.id) receipts.set(e.evidence.id, e.evidence);
        break;
      case 'semantic_route_selected':
      case 'semantic_route_switched':
        revision = e.revision; reset(e.to); break;
      case 'semantic_planner_unavailable':
        reset(e.active); break;
      case 'semantic_route_action':
        if (route === e.route_id) {
          bindings.set(e.callId, {revision,route:e.route_id});
          actions++;
        }
        break;
      case 'semantic_route_observation': {
        const r = receipts.get(e.evidence_id);
        if (!r) throw Error('Missing preceding native receipt: ' + e.evidence_id);
        const binding = bindings.get(r.callId);
        if (route === e.route_id && binding?.route === route && binding.revision === revision &&
            (!r.jobStage || r.jobStage === 'final')) {
          bindings.delete(r.callId);
          if (!rows.some(row => row.id === r.id)) rows.push(r);
          if (rows.length > 64) rows.shift();
        }
        break;
      }
      case 'semantic_replan_queued':
        if (e.kind === 'route_window' && !pending) compare('review');
        else if (e.kind !== 'initial' && e.kind !== 'route_window') protectedTriggers++;
        pending = e.kind; break;
      case 'semantic_planner_started':
        pending = e.kind; break;
      case 'pre_step_context_update':
        if (!pending) compare('continue');
        break;
    }
  }
  const {events, ...source} = trial;
  return {...source, opportunities, nativeMismatches, protectedTriggers, results, examples,
    ...(compareRoutes && {definedPoints,definedWindows,paired})};
}

const tasks = [];
let completeCampaigns;
for await (const line of createInterface({input:process.stdin, crlfDelay:Infinity})) {
  if (!line.trim()) continue;
  if (completeCampaigns) throw Error('Data after end of stream');
  const payload = JSON.parse(gunzipSync(Buffer.from(line.trim(),'base64')));
  if ('completeCampaigns' in payload) completeCampaigns = payload.completeCampaigns;
  else tasks.push(replay(payload));
}
if (!completeCampaigns || Object.values(completeCampaigns).reduce((a,b) => a+b,0) !== tasks.length ||
    Object.entries(completeCampaigns).some(([name, count]) => tasks.filter(t => t.campaign === name).length !== count))
  throw Error('Incomplete historical stream');
if (tasks.length === 0 || new Set(tasks.map(t => t.task)).size !== tasks.length)
  throw Error('Expected nonempty, task-disjoint campaign samples');
if (compareRoutes) {
  const historical = ['result','additional'].flatMap(group =>
    JSON.parse(readFileSync(new URL('timing-replay-'+group+'.json',import.meta.url),'utf8')).tasks);
  const id = t=>[t.campaign,t.trial,t.sha256].join('/');
  const prior = new Map(historical.map(t=>[id(t),t]));
  assert.deepEqual(new Set(tasks.map(id)),new Set(prior.keys()),'Archive differs from the registered 34 tasks');
  for (const task of tasks) {
    const old = prior.get(id(task));
    assert.equal(task.opportunities,old.opportunities,task.task+' native decisions');
    assert.equal(task.nativeMismatches,old.nativeMismatches,task.task+' native clock');
    for (const n of thresholds) assert.deepEqual(task.results['v1-'+n],old.results[n],task.task+' legacy decisions');
  }
}
const totals = Object.fromEntries(variants.map(({key:n}) => {
  const acc = counters();
  for (const t of tasks) for (const key of Object.keys(acc)) acc[key] += t.results[n][key];
  return [n, {...acc, changedTasks:tasks.filter(t => t.results[n].earlierReview+t.results[n].deferredReview > 0).length}];
}));
const runtimeSha256 = createHash('sha256').update(readFileSync(new URL('../src/review-timing.mjs',import.meta.url))).digest('hex');
console.log(JSON.stringify({schema:compareRoutes?2:1,study:'frozen Delta, historical diagnostic replay',
  ...(compareRoutes && {sourceHash:workflowSourceIdentity().sourceHash}),
  runtimeSha256, thresholds, officialOutcomeMeasured:false, modelCalls:0,
  units:'Unique frozen tasks, actual committed solver pre-step updates and native route-window queues. '
       +'After a timing difference each candidate is censored until the next observed route review; '
       +'later intervals use the recorded native state. Old journals lack the new validated public-check '
       +'annotations. These counts do not estimate new scores, calls or tokens.',
  taskCount:tasks.length, totals, tasks},null,2));
