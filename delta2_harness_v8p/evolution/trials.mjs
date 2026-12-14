import {createHash} from 'node:crypto';
import {readFileSync,readdirSync,realpathSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {packWindow} from '../src/window-signals.mjs';
import {reviewScope} from '../src/history-review.mjs';
import {decide,parsePolicy} from '../src/evolved-policy.mjs';
import {validateExploration} from '../src/harness-step.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {digest} from '../src/policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {read,requireValue as check,trial} from './timing-receipts.mjs';

const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const filename = name => typeof name==='string' && /^[a-z0-9][a-z0-9_-]*$/i.test(name);
const selected = e => ['semantic_route_selected','semantic_route_switched'].includes(e.event);
const aborted = e => ['semantic_planner_unavailable','semantic_plan_cancelled','semantic_plan_failed',
  'semantic_planner_skipped'].includes(e.event);

// Host transactions may append outcome before semantic_route_action. Only
// events inside this decision's own interval can complete the same call.
function executedTool(rows,route) {
  const dispatch=rows.find(e=>e.event==='semantic_route_action');
  if (!dispatch?.callId || dispatch.route_id!==route) return false;
  return rows.some(e=>{
    const row=e.evidence;
    if (!['outcome','background_job_evidence'].includes(e.event) || e.nativeError ||
        (e.callId??e.originCallId)!==dispatch.callId || row?.callId!==dispatch.callId ||
        !row.id || row.timedOut || row.aborted || row.executed!==true || row.complete!==true || row.nativeToolError ||
        (row.jobStage && row.jobStage!=='final')) return false;
    return rows.some(o=>o.event==='semantic_route_observation' && o.route_id===route &&
      o.callId===dispatch.callId && o.complete===true && o.evidence_id===row.id);
  });
}

function acceptedReview(rows,decision) {
  const matches=e=>e.trigger?.evolution?.decisionId===decision.decisionId &&
    e.trigger.evolution.action===decision.action;
  let started=false,admission=null,completed=false;
  for (const e of rows) {
    if (aborted(e) || e.event==='semantic_route_action') return false;
    if (e.event==='semantic_planner_started') {
      if (started || !matches(e)) return false;
      started=true;
    }
    if (e.role==='semantic_planner' && e.event==='request_admitted') {
      if (!started || admission!==null || !Number.isSafeInteger(e.usage?.requests) || e.usage.requests<=0) return false;
      admission=e.usage.requests;
    }
    if (e.role==='semantic_planner' && e.event==='request_completed') {
      if (completed || admission===null || e.completed!==true || e.usage?.requests!==admission) return false;
      completed=true;
    }
    if (selected(e)) return completed && matches(e) && e.source==='planner' &&
      e.revision===decision.revision+1 && e.from===decision.routeId && !!e.to &&
      (e.to!==e.from)===(e.event==='semantic_route_switched');
  }
  return false;
}

// A planner decision alone is insufficient. Inspect only the first dispatch
// within this selection. An outcome can be logged before its dispatch.
export function followThrough(interval,prior=[]) {
  const at=interval.findIndex(selected);
  if(at<0)return null;
  const plan=interval[at], pages=plan.trigger?.history?.pages??[];
  const suffix=interval.slice(at+1);
  const stop=suffix.findIndex(e=>selected(e)||aborted(e)||e.event==='semantic_planner_started'||e.event==='harness_decision');
  const rows=stop<0?suffix:suffix.slice(0,stop);
  const dispatch=rows.find(e=>e.event==='semantic_route_action');
  const reads=[];
  for(const e of rows) {
    if(e===dispatch || (dispatch && e.event==='outcome' && e.callId===dispatch.callId))break;
    if(e.event==='history_read')reads.push(e.page??e);
  }
  const first=dispatch && rows.find(e=>e.event==='outcome' && e.callId===dispatch.callId)?.evidence;
  const keys=first?packWindow([...prior,first]).map(r=>r[5]):[];
  const key=keys.pop(), repeatedNative=!!key && keys.includes(key);
  return {switched:plan.from!==plan.to,reads:reads.length,repeatedNative,
    repeated:Number(repeatedNative)+reads.filter(r=>pages.some(p=>p.id===r.id && p.offset===r.offset)).length,
    completed:executedTool(rows,plan.to)};
}

export function trialDecisions(events,parent,candidate,followUps) {
  const policyId=reviewPolicyId(candidate), ids=new Set(), changes=[];
  let active=null;
  for (let i=0;i<events.length;i++) {
    const e=events[i];
    if (selected(e)) active=e;
    if (e.event!=='harness_decision') continue;
    const {decisionId,features,action,ruleIndex,routeId,revision}=e;
    check(e.policyId===policyId && typeof decisionId==='string' && /^[a-f0-9]{64}$/.test(decisionId) &&
      !ids.has(decisionId) && typeof routeId==='string' && routeId.length>0 &&
      Number.isSafeInteger(revision) && revision>0 &&
      (!active || (active.to===routeId && active.revision===revision)), 'unbound or duplicate v8 decision');
    ids.add(decisionId);
    const expected=decide(candidate,features);
    check(e.baseline===(features.baselineReview?'review':'continue') &&
      expected.action===action && expected.ruleIndex===ruleIndex, 'decision differs from executable policy');
    const baseline=decide(parent,features).action;
    if (baseline===action) continue;
    let j=i+1;
    for (;j<events.length;j++) {
      const next=events[j];
      if (next.event==='harness_decision' || aborted(next)) break;
      if (action==='continue' && (next.event==='semantic_planner_started' || selected(next))) break;
    }
    const interval=events.slice(i+1,j);
    const confirmed=action==='continue'?executedTool(interval,routeId):acceptedReview(interval,e);
    if(!confirmed)continue;
    const change={features,action,baseline,ruleIndex};
    if(action!=='continue' && followUps) {
      const previous=[];
      if(features.periodic)for(let k=i-1;k>=0 && !selected(events[k]);k--) {
        const row=events[k].evidence;
        if(events[k].event==='outcome' && row?.semanticRoute===e.routeId)previous.push(row);
      }
      const result=followThrough(interval,previous);
      followUps.push({decisionId,...change,...result});
      if(!result.completed || result.repeated)continue;
    }
    changes.push(change);
  }
  return changes;
}

function unique(seen,value,kind) {
  check(!seen.has(value),'reused '+kind);
  seen.add(value);
}

// Both arms expose the same compact decision log. Task text, page contents
// and policy-internal IDs stay out of the proposal features.
function opportunities(events) {
  // Recheck the same explicit route-evaluation contract used at runtime.
  for (const e of events) {
    if (!selected(e) || e.source!=='planner' || !e.trigger?.evolution) continue;
    validateExploration({routes:e.proposed_ids?.map(id=>({id})),evaluations:e.evaluations},
      {active:e.from,pending:e.trigger});
  }
  return events.filter(e=>e.event==='harness_decision').map(e=>{
    const {routeId,revision,clock,tools,evidenceIds,features,scope,action}=e;
    check(Number.isSafeInteger(clock) && clock>=0 && Number.isSafeInteger(tools) && tools>0 &&
      reviewScope(scope) && Array.isArray(evidenceIds) && evidenceIds.length>0 &&
      evidenceIds.every(id=>/^E[1-9]\d*$/.test(id)) &&
      digest([routeId,revision,clock,tools,evidenceIds,features,scope])===e.decisionId,
      'invalid v8 decision evidence binding');
    return {features,action,revision,routeId,clock};
  });
}

/** Read official, complete two-arm Harbor runs. No caller-supplied score shortcuts. */
export function pairedTrials(directory,parent,candidate) {
  const root=realpathSync(directory), at=file=>read(path.join(root,file));
  const ready=at('ready.json');
  check(ready.passed===true,'campaign not sealed');
  for (const name of ['timing-plan.json','paired-study.json','claimed-pending.json','protocol.json','budget-profile.json'])
    check(ready.files[name]===sha(readFileSync(path.join(root,name))),'changed sealed file '+name);
  const {studyId,...study}=at('paired-study.json'), plan=at('timing-plan.json'), protocol=at('protocol.json');
  const policies={incumbent:parsePolicy(parent),challenger:parsePolicy(candidate)};
  const tasks=study.tasks, source=workflowSourceIdentity().sourceHash;
  check(studyId===sha(JSON.stringify(study)) && plan.validation===studyId && Number.isFinite(Date.parse(study.createdAt)) &&
    study.sourceHash===source && plan.sourceHash===source && equal(plan.policies,policies) &&
    (!Object.hasOwn(study,'policies') || equal(study.policies,policies)) &&
    equal(protocol.timing,plan) && protocol.monitorEnabled===false && !equal(parent,candidate) &&
    Array.isArray(tasks) && tasks.length && tasks.every(filename) && new Set(tasks).size===tasks.length &&
    equal(tasks,plan.tasks),'invalid v8 study, policy pair or source identity');
  const roster=at('claimed-pending.json').rows, admitted=at('admissions.json').rows;
  const triples=rows=>rows.map(r=>JSON.stringify([r.task,r.arm,r.job])).sort();
  check(roster.length===2*tasks.length && equal(triples(roster),triples(admitted)) &&
    equal(at('budget-profile.json').jobs,roster.map(row=>row.job)) &&
    roster.every(row=>filename(row.job) && row.stage==='first') &&
    new Set(roster.map(row=>row.job)).size===roster.length,'unexpected trial roster');
  const attempts=new Set(), results=new Set(), leases=new Set();
  let shared;
  return tasks.map(task=>{
    const pair={task};
    let environment;
    for (const [arm,policy] of Object.entries(policies)) {
      const jobs=roster.filter(r=>r.task===task && r.arm===arm);
      check(jobs.length===1,'missing or duplicate pair cell');
      const job=path.join(root,'jobs',jobs[0].job);
      const trials=readdirSync(job,{withFileTypes:true}).filter(d=>d.isDirectory()||d.isSymbolicLink());
      check(trials.length===1 && trials[0].isDirectory(),'expected one fresh trial per cell');
      const dir=path.join(job,trials[0].name), live=path.join(dir,'agent/live');
      check(realpathSync(dir)===dir,'redirected trial directory');
      const pin=read(path.join(live,'monitor-ablation.json'));
      check(equal([pin.arm,pin.trialArm,pin.task,pin.validation,pin.monitorEnabled,pin.plannerEnabled,pin.criticEnabled,
        pin.plannerProtocol,pin.policyId,pin.policy],
        ['monitor-off',arm,task,studyId,false,true,true,3,reviewPolicyId(policy),policy]),'wrong active treatment');
      const {events,leases:requests,...row}=trial(dir,task,policy,studyId,source,study.createdAt);
      shared??=row.config;
      environment??=row.environment;
      check(equal(row.config,shared) && equal(row.environment,environment),'mismatched protocol, task or image');
      unique(attempts,row.attempt,'attempt');
      unique(results,row.resultId,'result');
      for (const lease of requests) unique(leases,lease,'physical request');
      const changed=trialDecisions(events,parent,policy,arm==='challenger'?(pair.followUps=[]):undefined);
      pair[arm+'Opportunities']=opportunities(events);
      if (arm==='challenger') pair.interventions=changed;
      pair[arm==='incumbent'?'before':'after']=row;
    }
    return pair;
  });
}
