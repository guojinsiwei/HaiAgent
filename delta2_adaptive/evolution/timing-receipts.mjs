import {readFileSync, readdirSync, realpathSync, existsSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {appendPage,historySignal} from '../src/history-review.mjs';
import {digest} from '../src/policy.mjs';
import {seedWorkflow} from '../src/workflow.mjs';

export const read = file => JSON.parse(readFileSync(file, 'utf8'));
const lines = file => readFileSync(file, 'utf8').trim().split(/\r?\n/u).map(line => JSON.parse(line));
const string = v => typeof v === 'string' && v.length > 0;
const uint = n => Number.isSafeInteger(n) && n >= 0;
export function requireValue(ok, message) { if (!ok) throw Error(message); }

// Only an exact alias or the same alias followed by a valid snapshot date.
// Never infer a shared identity solely from a provider name or model family.
export function isDatedSnapshot(alias, returned) {
  if (!string(alias) || !string(returned) || !returned.startsWith(alias+'-')) return false;
  const match = /^(\d{4})(-?)(\d{2})\2(\d{2})$/u.exec(returned.slice(alias.length+1));
  if (!match) return false;
  const iso = match[1]+'-'+match[3]+'-'+match[4];
  const ms = Date.parse(iso+'T00:00:00Z');
  return Number.isFinite(ms) && new Date(ms).toISOString().slice(0,10) === iso;
}

// Current Responses transport uses one lease per physical POST, including retries.
// Its four normalized counters are disjoint, so cache reads are counted once.
export function physicalUsage(events, model, endpoint, route) {
  const leases = new Map(), identities = new Map(), accepted = new Map(), settlements = new Map();
  const outgoing = route.filter(e => e.event === 'request');
  const shapes = route.filter(e => e.event === 'request_shape');
  const wire = new Set(outgoing.map(e => e.lease)), shapeIds = new Set(shapes.map(e => e.lease));
  requireValue(outgoing.length === wire.size && shapes.length === shapeIds.size && equal(wire,shapeIds) &&
    [...outgoing,...shapes].every(e => string(e.lease) && e.model === model), 'incomplete wire request receipts');
  for (const event of events) {
    const {lease} = event;
    if (event.event === 'request') {
      requireValue(wire.has(lease) && !leases.has(lease) && event.requested_model === model &&
        event.endpoint === endpoint && string(event.role) && event.time != null &&
        event.logical_request != null, 'invalid physical request identity');
      leases.set(lease, event);
    } else if (event.event === 'llm_identity') {
      requireValue(leases.has(lease) && !identities.has(lease) &&
        (event.returned_model === model || isDatedSnapshot(model,event.returned_model) || (event.returned_model == null &&
          event.returned_model_status === 'not_disclosed')), 'mismatched returned model or lease');
      identities.set(lease, [event.returned_model, event.model_version, event.model_snapshot, event.system_fingerprint].map(v => v ?? null));
    } else if (event.event === 'settlement_attempt') {
      requireValue(leases.has(lease) && !settlements.has(lease) && event.usage_known === true && uint(event.tokens),
        'incomplete usage settlement');
      settlements.set(lease,event.tokens);
    } else if (event.event === 'settlement_accepted') {
      const counts = ['input_tokens','cache_read_input_tokens','cache_creation_input_tokens','output_tokens'].map(k => event.usage?.[k]);
      const total=counts.reduce((a,b)=>a+b,0);
      requireValue(leases.has(lease) && !accepted.has(lease) && counts.every(uint) &&
        event.tokens === total && settlements.get(lease) === total, 'invalid physical usage');
      accepted.set(lease,total);
    }
  }
  requireValue(leases.size > 0 && leases.size === wire.size && leases.size === accepted.size && leases.size === identities.size, 'incomplete usage or model identity receipts');
  const observed = {};
  for (const value of identities.values()) {
    const key = JSON.stringify(value);
    observed[key] = (observed[key] ?? 0) + 1;
  }
  const tokens = [...accepted.values()].reduce((a,b) => a+b, 0);
  requireValue(uint(tokens) && tokens > 0, 'invalid total usage');
  const roles = Object.create(null);
  for (const [lease, request] of leases) {
    const entry = roles[request.role] ??= {requests:0,tokens:0};
    entry.requests++;
    entry.tokens+=accepted.get(lease);
  }
  return {tokens, requests:leases.size, observed, roles:Object.fromEntries(Object.entries(roles))};
}

// A queued soft review can be superseded by a Monitor or native hard trigger.
// Count it as exercised only after an actual window review starts. A deferred
// review counts once the Solver executes another tool on the same route.
export function timingExposure(events,pin) {
  const receipt={decisions:0, differentFromFixed:0, differentFromNative:0, divergencesFromFixed:0, divergencesFromNative:0};
  if (pin.policy?.version>=3) receipt.executedReasons=[];
  const independent=pin.policy?.version===4;
  const history=pin.policy?.version===5;
  if (history) Object.assign(receipt,{historyResponses:0,historySwitches:0,historyFollowups:[]});
  const routeConditions = pin.policy?.version === 2;
  if (routeConditions) receipt.executedDifferentlyFromLegacy = 0;
  // Host transactions can append outcome before semantic_route_action. Join by
  // native call/evidence IDs; journal order still decides which timing choice ran.
  const completed = new Map(), acknowledged = new Map();
  for (const e of events) {
    if (e.event === 'outcome' || e.event === 'background_job_evidence') {
      const row=e.evidence, id=e.callId ?? e.originCallId;
      if (row?.complete === true && row.executed === true && !e.nativeError && !row.nativeToolError &&
          (!row.jobStage || row.jobStage === 'final') && string(id) && id === row.callId && string(row.id)) completed.set(id,row.id);
    }
    if (e.event === 'semantic_route_observation' && e.complete === true && string(e.callId))
      acknowledged.set(e.callId,{id:e.evidence_id,route:e.route_id,time:e.time});
  }
  function credit(choice,event,confirmation) {
    if (choice.action !== choice.fixedAction && receipt.executedReasons) {
      requireValue(string(choice.reason),'missing executed intervention reason');
      if (!receipt.executedReasons.includes(choice.reason)) receipt.executedReasons.push(choice.reason);
    }
    if (choice.action !== choice.fixedAction && !receipt.firstExecutedFixedDivergence) {
      receipt.firstExecutedFixedDivergence = {
        route:choice.routeId,revision:choice.revision??null,reason:choice.reason??null,
        actionsSinceReview:choice.actionsSinceReview??null,action:choice.action,fixedAction:choice.fixedAction,
        evidenceIds:choice.evidenceIds??[],decisionAt:choice.time??null,confirmationAt:event.time??null,...confirmation
      };
    }
    receipt.differentFromFixed+=Number(choice.action !== choice.fixedAction);
    receipt.differentFromNative+=Number(choice.action !== choice.nativeAction);
    if (routeConditions) receipt.executedDifferentlyFromLegacy+=Number(choice.action !== choice.legacyAction);
  }
  let pending=null, review=null, accepted=null, admitted=null, pages=[], group=null, followup=null;
  let reviewRequest=null;
  for (const e of events) {
    if (history) {
      // A completed review and a change in subsequent behavior are separate
      // observations. Follow only this revision until the next real action.
      if (e.event==='tool_admitted') {
        admitted=e;
        if (followup) followup.row.firstTool??=e.name;
      }
      if (followup && e.event==='semantic_route_action' && e.route_id===followup.route) {
        const obs=acknowledged.get(e.callId);
        if (obs && obs.route===e.route_id && completed.get(e.callId)===obs.id) {
          followup.row.nextNativeEvidence=obs.id;
          followup=null;
        }
      }
      if (e.event==='history_read' && e.page) {
        const p=e.page;
        requireValue(admitted?.name==='kz_history' && string(admitted.callId) &&
          digest(admitted.callId)===p.call && admitted.usage.tools===p.tools && admitted.usage.requests===p.request &&
          p.id===e.id && p.offset===e.offset,'unbound history page');
        const route=[e.routeId,e.revision];
        if (followup && followup.row.revision===e.revision && e.routeId===followup.route &&
            followup.pages.some(old=>old.scope===p.scope && old.id===p.id &&
              old.offset===p.offset && old.hash===p.hash)) followup.row.repeatLookups++;
        pages=appendPage(equal(group,route)?pages:[],p);
        group=route;
        admitted=null;
      }
      if (e.event==='semantic_planner_started' || e.event==='semantic_planner_unavailable' ||
          e.event==='semantic_plan_cancelled' || e.event==='semantic_plan_failed') accepted=null;
      if (['semantic_planner_unavailable','semantic_plan_cancelled','semantic_plan_failed'].includes(e.event)) {
        pages=[];review=null;pending=null;
      }
      if (e.event==='semantic_route_selected' || e.event==='semantic_route_switched') {
        followup=null;
        if (accepted && e.trigger?.history) {
          requireValue(e.source==='planner' && e.from===accepted.routeId && e.revision===accepted.revision+1 &&
            equal(e.trigger.history,accepted.history) && equal(e.trigger.evidence_ids,accepted.evidenceIds) &&
            string(e.to) && (e.to!==e.from)===(e.event==='semantic_route_switched'),'unmatched history review outcome');
          credit(accepted,e,{confirmation:'planner_response_completed',triggerId:e.trigger.history.triggerId,
            selectedRoute:e.to,switched:e.to!==e.from});
          receipt.historySwitches+=Number(e.to!==e.from);
          const row={revision:e.revision,switched:e.to!==e.from,firstTool:null,repeatLookups:0,nextNativeEvidence:null};
          receipt.historyFollowups.push(row);
          followup={row,route:e.to,pages};
        }
        pages=[];accepted=null;review=null;
      }
    }
    if (history && review?.history && e.event==='request_admitted' && e.role==='semantic_planner') {
      requireValue(uint(e.usage?.requests) && e.usage.requests>pages.at(-1)?.request && reviewRequest===null,
        'invalid history review admission');
      reviewRequest=e.usage.requests;
    }
    if (review && e.event === 'request_completed' && e.role === 'semantic_planner') {
      if (e.completed === true) {
        if (history && review.history) {
          requireValue(reviewRequest!==null && reviewRequest===e.usage?.requests,'missing history review admission');
          accepted=review;receipt.historyResponses++;
        }
        else credit(review,e,{confirmation:'planner_response_completed'});
      }
      review=null;
    }
    if (e.event === 'semantic_planner_started' || e.event === 'semantic_planner_unavailable') review=null;
    if (e.event === 'delta_review_timing') {
      requireValue(e.policyId === pin.policyId && string(e.routeId) &&
        ['action','fixedAction','nativeAction'].every(k=>['review','continue'].includes(e[k])), 'invalid timing decision receipt');
      if (independent && e.action!==e.fixedAction) {
        const expected = pin.policy.readRepeats ? 'repeated_route_reads' : 'repeated_failed_check';
        requireValue(e.action==='review' && e.nativeAction==='continue' && e.reason===expected &&
          Array.isArray(e.evidenceIds) && e.evidenceIds.length>=2 && e.evidenceIds.every(string) &&
          new Set(e.evidenceIds).size===e.evidenceIds.length, 'unregistered v4 timing intervention');
      }
      if (history && (e.action!==e.fixedAction || e.history)) {
        const signal=historySignal(pages,pin.policy.historyRepeats);
        requireValue(signal && equal(group,[e.routeId,e.revision]) && !admitted &&
          e.action==='review' && e.fixedAction==='continue' && e.nativeAction==='continue' &&
          e.reason==='repeated_history_reads' && equal(signal,e.history) &&
          equal(e.evidenceIds,[...new Set(signal.pages.map(p=>p.id))]),'unverified history intervention');
      }
      if (routeConditions) requireValue(['review','continue'].includes(e.legacyAction), 'missing legacy shadow timing decision');
      receipt.decisions++;
      receipt.divergencesFromFixed+=Number(e.action !== e.fixedAction);
      receipt.divergencesFromNative+=Number(e.action !== e.nativeAction);
      pending=e;
    } else if (pending) {
      const started=e.event === 'semantic_planner_started';
      const continued=e.event === 'semantic_route_action' && e.route_id === pending.routeId && string(e.callId);
      if (started && e.trigger?.kind === 'route_window' && pending.action === 'review') {
        if (history && pending.history)
          requireValue(equal(e.trigger.history,pending.history) && equal(e.trigger.evidence_ids,pending.evidenceIds),
            'wrong history trigger');
        if (independent && pending.action!==pending.fixedAction)
          requireValue(Array.isArray(e.trigger.evidence_ids) && e.trigger.evidence_ids.includes(pending.evidenceIds.at(-1)),
            'v4 review missing its triggering observation');
        reviewRequest=null;
        review=pending;
        pending=null;
      } else if (continued && pending.action === 'continue') {
        const obs=acknowledged.get(e.callId);
        if (completed.has(e.callId) && obs?.id === completed.get(e.callId) && obs.route === pending.routeId)
          credit(pending,obs,{confirmation:'native_tool_completed',callId:e.callId,evidenceId:obs.id});
        pending=null;
      } else if (started || ['semantic_route_selected','semantic_route_switched'].includes(e.event) ||
          (e.event === 'semantic_replan_queued' && e.trigger?.kind !== 'route_window')) pending=null;
    }
  }
  return receipt;
}

/** Read the actual Harbor result, supervisor admission, native runtime and provider receipts. */
export function trial(directory, taskId, policy, binding, sourceHash, earliestStart) {
  const root = realpathSync(directory), campaign = path.resolve(root,'../../..'), live = path.join(root,'agent/live');
  const result = read(path.join(root,'result.json')), exit = read(path.join(live,'agent-exit.json'));
  const lifecycle = read(path.join(root,'lifecycle.json'));
  const job = path.basename(path.dirname(root));
  const admits = read(path.join(campaign,'admissions.json')).rows.filter(r => r.job === job);
  const score = result.verifier_result?.rewards?.reward;
  requireValue(admits.length === 1 && admits[0].task === taskId && admits[0].state === 'done' &&
    admits[0].engineering_clean === true && admits[0].result?.engineering_clean === true &&
    admits[0].result.reward === score && admits[0].attempt_id === exit.attempt_id, 'unscored or engineering failure');
  requireValue(string(result.task_checksum) && string(result.id) && result.task_name === taskId && result.trial_name === path.basename(root) &&
    result.exception_info === null && Date.parse(result.started_at) >= Date.parse(earliestStart) && Date.parse(result.finished_at) >= Date.parse(result.started_at) &&
    [0,1].includes(score) && read(path.join(root,'verifier/reward.txt')) === score, 'invalid or pre-registration official result');
  requireValue(string(exit.attempt_id) && lifecycle.attempt_id === exit.attempt_id && lifecycle.stage === 'cleanup_succeeded' &&
    lifecycle.failures?.length === 0 && !existsSync(path.join(live,'provider-stop.json')) &&
    (admits[0].result.budget_exhausted === true || (exit.exit_code === 0 && !exit.signal && !exit.timed_out && !exit.stopped_by)), 'invalid solver termination');
  const p = read(path.join(campaign,'protocol.json')), b = read(path.join(campaign,'budget-profile.json'));
  const actual = read(path.join(live,'algorithm-identity.json')), image = read(path.join(root,'agent/image-check.json')).signature;
  const limits = [b.requests_per_task,b.tools_per_task,b.solver_seconds,b.task_limit_microcny];
  const tokenCaps = [b.input_ceiling_tokens,b.max_output_tokens,b.provider_billed_output_reservation_tokens];
  requireValue(p.cross_task_memory === false && string(p.benchmark) && string(p.commit) && string(p.model) &&
    p.model === b.model && string(p.endpoint) && p.endpoint === b.endpoint && Object.hasOwn(p,'temperature') && Object.hasOwn(p,'thinking') &&
    image?.images && Object.keys(image.images).length > 0 && [...limits,...tokenCaps].every(n => uint(n) && n > 0) &&
    equal(limits,[actual.request_limit,actual.tool_limit,actual.solver_seconds,actual.per_task_cny * 1e6]), 'invalid host protocol or actual limits');
  const files = readdirSync(path.join(live,'kz')).filter(n => n.endsWith('.jsonl'));
  requireValue(files.length === 1, 'missing unique native session');
  const journal = path.join(live,'kz',files[0]), checkpoint = read(journal.slice(0,-1)), events = lines(journal);
  const pin = checkpoint.reviewTimingPin;
  requireValue(!existsSync(journal.slice(0,-1)+'.txn') && string(checkpoint.session) && events.every(e => e.session === checkpoint.session) &&
    equal(pin?.policy, policy) && pin.policyId === reviewPolicyId(policy) && pin.taskId === taskId && pin.validationId === binding &&
    pin.sourceHash === sourceHash && string(pin.baseConfigId) && pin.workflowId === seedWorkflow().id, 'wrong study, source or timing policy');
  const pins = events.filter(e => e.event === 'delta_review_policy_loaded');
  requireValue(pins.length > 0 && pins.every(e => Object.entries(pin).every(([k,v]) => equal(e[k],v))) &&
    !events.some(e => e.event?.startsWith('delta2_workflow_') && (e.nodes?.length > 1 || (e.workflowId && e.workflowId !== pin.workflowId))),
    'missing timing load proof or auxiliary workflow ran');
  const exposure = timingExposure(events,pin);
  const usage = physicalUsage(lines(path.join(live,'provider-events.jsonl')),p.model,p.endpoint,lines(path.join(live,'route.jsonl')));
  const config = {benchmark:p.benchmark, commit:p.commit, model:p.model, endpoint:p.endpoint, temperature:p.temperature,
    thinking:p.thinking, effort:p.reasoning_effort ?? null, limits, tokenCaps, cliCritic:actual.cli_critic, compactRoles:actual.compact_roles,
    baseConfigId:pin.baseConfigId, seed:p.seed ?? null, providerGroup:p.provider_group ?? null,
    transportGuard:p.shared_provider_guard_sha256 ?? null, wireRecovery:p.wire_recovery ?? null,
    modelConcurrency:p.model_request_concurrency ?? null};
  return {taskId, trial:root, attempt:exit.attempt_id, score,...usage, config, environment:{image,checksum:result.task_checksum}, ...exposure};
}
