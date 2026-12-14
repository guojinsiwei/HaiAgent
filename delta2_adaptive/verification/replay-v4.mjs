// Same-prefix diagnostics only. Never infer model behavior after a changed action.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {join} from 'node:path';
import {createInterface} from 'node:readline';
import {gunzipSync} from 'node:zlib';
import {reviewTimingDecision,reviewPolicyId} from '../src/review-timing.mjs';
import {independentPolicies,policies as historicalPolicies} from '../evolution/fork-selection.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const {fixed,...candidates}=independentPolicies;
const policies={v2:fixed,v3:historicalPolicies.early,...candidates};
const archive='../../experiment_records/tb2-delta2-nomonitor-evolution-20261213/';
const load=name=>JSON.parse(readFileSync(new URL(name+'.json',import.meta.url)));
const legacy=['result','additional'].flatMap(name=>load('timing-replay-'+name).tasks);
const legacyV2=load('route-condition-replay').tasks;
const exposure=JSON.parse(readFileSync(join(process.argv[2],'history-exposure.json')));
const monitor=load(archive+'fixed-v2-compatibility');
const validation=load(archive+'heldout-roster');
const source=workflowSourceIdentity().sourceHash;

function replay(trial) {
  const {task,arm='legacy',campaign,sha256,state,clean,sourceHash}=trial;
  const actual=arm==='legacy'?'native':arm==='evolved'?'v3':'v2';
  const historical=actual==='native';
  if (!historical) assert.deepEqual(trial.policy,policies[actual]);
  const receipts=new Map(),bound=new Set(),checks=new Map();
  let route,revision,definition,actions=0,rows=[],pending,lastKey;
  let points=0, omittedClock=0, annotatedReceipts=0, defined=0, recoveredCallIds=0;
  const first={},inputs=createHash('sha256');
  function compare(observed,e) {
    const unresolvedAction=bound.size>0;
    if (historical) {
      if (!route||!actions) return;
      const key=[revision,actions,rows.at(-1)?.id,unresolvedAction,observed].join('/');
      if (key===lastKey) return;
      lastKey=key;
      if ((actions>=trial.window?'review':'continue')!==observed) { omittedClock++; return; }
    } else {
      assert.equal(e.policyId,reviewPolicyId(trial.policy),task+' policy');
      assert.deepEqual([route,revision,actions,unresolvedAction],[e.routeId,e.revision,e.actionsSinceReview,e.unresolvedAction],task+' window');
    }
    const state={
      route:definition,actionsSinceReview:actions,window:historical?trial.window:e.window,unresolvedAction,
      rows:rows.map(r=>checks.has(r.id)?{...r,reviewChecks:checks.get(r.id)}:r)
    };
    inputs.update(JSON.stringify(state)+'\n');
    if (definition) defined++;
    points++;
    for (const [name,policy] of Object.entries(policies)) {
      if (first[name]) continue; // do not reset censoring at a later route
      const result=reviewTimingDecision({...state,policy});
      if (name===actual) {
        for (const key of Object.keys(result)) assert.deepEqual(result[key],e[key],task+' '+points+' logged '+key);
      }
      if (observed===result.action) continue;
      const last=rows.at(-1);
      if (result.reason==='repeated_route_reads') {
        const tail=rows.slice(-(policy.readRepeats??policy.stallThreshold));
        assert.ok(new Set(tail.map(r=>r.key)).size>=2,task+' repeated key support');
        for (const receipt of tail) {
          const prior=rows.slice(0,rows.indexOf(receipt)).findLast(r=>r.key===receipt.key);
          assert.ok(prior && prior.stdout===receipt.stdout && prior.after===receipt.after,task+' repeated page');
        }
      }
      const utility=last?.exitCode===127 && /\b(ps|pgrep): (?:command )?not found\b/u.exec(last.stderr??'')?.[1];
      first[name]={point:points,revision,actions,clock:e.clock,latest:last?.id,
        observed,before:historical?'native_window':e.reason,action:result.action,reason:result.reason,
        evidenceIds:result.evidenceIds,
        ...(utility&&{missingUtility:utility})};
    }
  }
  for (const e of trial.events) {
    if (['semantic_route_selected','semantic_route_switched','semantic_planner_unavailable'].includes(e.event)) {
      route=e.to??e.active; revision=e.revision??revision; actions=0;
      definition=null; rows=[]; bound.clear(); checks.clear(); pending=null; lastKey=null;
    }
    if (Object.hasOwn(e,'routeDefinition')) definition=e.routeDefinition;
    if (e.evidence?.id) receipts.set(e.evidence.id,e.evidence);
    if (e.event==='semantic_route_action'&&e.route_id===route) {bound.add(e.callId); actions++;}
    if (e.event==='semantic_route_observation'&&e.route_id===route) {
      const row=receipts.get(e.evidence_id);
      // Older Delta wrote the original action ID only in the native receipt.
      assert.ok(row&&row.callId&&(historical||row.callId===e.callId),task+' receipt');
      if (!bound.has(row.callId)||(row.jobStage&&row.jobStage!=='final')) continue;
      if (e.callId==null) recoveredCallIds++;
      bound.delete(row.callId);
      rows.push(row);
      if (rows.length>64) checks.delete(rows.shift().id);
    }
    if (e.event==='delta_review_check_observed') {
      assert.deepEqual([route,revision,rows.at(-1)?.id],[e.routeId,e.revision,e.evidenceId],task+' check owner');
      checks.set(e.evidenceId,e.checks); annotatedReceipts++;
    }
    if (e.event==='delta_review_timing') compare(e.action,e);
    // Journals from before the timing hook expose only scheduler commitments.
    if (!historical) continue;
    if (e.event==='semantic_replan_queued'&&e.kind==='route_window'&&!pending) compare('review',e);
    if (e.event==='semantic_replan_queued'||e.event==='semantic_planner_started') pending=e.kind;
    if (e.event==='pre_step_context_update'&&!pending) compare('continue',e);
  }
  if (historical) {
    const row=legacy.find(t=>t.campaign===campaign&&t.task===task&&t.trial===trial.trial);
    assert.deepEqual([sha256,points,omittedClock],[row.sha256,row.opportunities,row.nativeMismatches],task+' identity');
    const reference=legacyV2.find(t=>t.sha256===sha256).examples.find(e=>e.version===2&&e.threshold===3);
    for (const key of ['revision','actions','reason'])
      assert.equal(first.v2?.[key],reference?.[key],task+' historical v2 '+key);
    const exposed=exposure.find(t=>t.sha256===sha256).firstByObservedRoute.find(x=>x.early);
    // A legacy report may include other route windows after the first change.
    if (!first.v2 || first.v3?.point<first.v2.point) {
      assert.deepEqual(exposed&&[exposed.revision,exposed.actions,exposed.reason,exposed.eid],
        first.v3&&[first.v3.revision,first.v3.actions,first.v3.reason,first.v3.latest],task+' legacy v3');
    }
  } else if (arm==='monitor-off') {
    const row=monitor.find(t=>t.task===task);
    if (!row.skip) assert.deepEqual([sha256,points],[row.journalSha256,row.compared],task+' identity');
  }
  const group=historical?'legacyDiagnostic':!clean||state!=='done'?'engineeringPrefix':
    arm==='monitor-off'?'previousMonitorOff':arm==='evolved'?'retrospectiveV3':'retrospectiveV2';
  return {group,task,arm,campaign,sourceHash,sha256,actual,state,points,defined,annotatedReceipts,recoveredCallIds,omittedClock,
    inputSha256:inputs.digest('hex'),first};
}

const trials=[];
let completed;
for await (const line of createInterface({input:process.stdin,crlfDelay:Infinity})) {
  const trial=JSON.parse(gunzipSync(Buffer.from(line,'base64')));
  if (trial.completeCampaigns) {
    assert.ok(!completed);
    completed=trial.completeCampaigns;
    for (const [campaign,n] of Object.entries(completed))
      assert.equal(trials.filter(t=>t.campaign===campaign).length,n);
  } else {
    assert.equal(Boolean(trial.arm),Boolean(completed));
    trials.push(replay(trial));
  }
}
assert.ok(completed);
for (const [arm,expected] of Object.entries({legacy:legacy.map(t=>t.task),'monitor-off':monitor.map(t=>t.task),
  fixed:validation,evolved:validation})) {
  assert.deepEqual(trials.filter(t=>t.arm===arm).map(t=>t.task).sort(),[...expected].sort());
}
const summary={};
for (const [group,rows] of Object.entries(Object.groupBy(trials,t=>t.group))) {
  const sum=key=>rows.reduce((s,t)=>s+t[key],0);
  summary[group]={journals:rows.length,withDecisions:rows.filter(t=>t.points>0).length,
    decisions:sum('points'),defined:sum('defined'),annotatedReceipts:sum('annotatedReceipts'),
    recoveredCallIds:sum('recoveredCallIds'),
    changedJournals:Object.fromEntries(Object.keys(policies).map(k=>[k,rows.filter(t=>t.first[k]).length])),
    // Binary actions. If both first change at the same point, no difference
    // between those candidates was observed before leaving the logged prefix.
    changedVsV2BeforeCensoring:Object.fromEntries(Object.keys(policies).filter(k=>k!=='v2').map(k=>
      [k,rows.filter(t=>t.first[k]?.point!==t.first.v2?.point).map(t=>t.task)]))};
}
assert.equal(workflowSourceIdentity().sourceHash,source);
const report={schema:1,sourceHash:source,modelCalls:0,toolActions:0,measuredCandidateOutcomes:false,
  method:'First action difference per journal and policy against its recorded behavior. No resets after divergence. Legacy Delta lacks explicit public-check annotations. Validation was previously examined. Engineering prefixes are separate. Counts cannot estimate pass rate or token savings.',
  policies,summary,trials};
mkdirSync(process.argv[2],{recursive:true});
writeFileSync(join(process.argv[2],'journal-replay.json'),JSON.stringify(report,null,2)+'\n');
console.log(JSON.stringify(summary,null,2));
