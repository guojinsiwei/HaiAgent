// Frozen v5 Harbor and physical-usage checks. v8 intervention attribution lives in trials.mjs.
import {readFileSync, readdirSync, realpathSync, existsSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {reviewPolicyId} from '../src/review-timing.mjs';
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
  const provider = lines(path.join(live,'provider-events.jsonl'));
  const usage = physicalUsage(provider,p.model,p.endpoint,lines(path.join(live,'route.jsonl')));
  const requests = provider.filter(e => e.event === 'request');
  requireValue(!Object.hasOwn(usage.roles,'monitor') && usage.roles.solver?.requests>0,
    'unexpected Monitor call or missing Solver');
  const planners = events.filter(e => e.event==='request_completed' && e.completed===true && e.role==='semantic_planner');
  requireValue(planners.length <= (usage.roles.semantic_planner?.requests ?? 0),'missing physical Planner request');
  const config = {benchmark:p.benchmark, commit:p.commit, model:p.model, endpoint:p.endpoint, temperature:p.temperature,
    thinking:p.thinking, effort:p.reasoning_effort ?? null, limits, tokenCaps, cliCritic:actual.cli_critic, compactRoles:actual.compact_roles,
    baseConfigId:pin.baseConfigId, seed:p.seed ?? null, providerGroup:p.provider_group ?? null,
    transportGuard:p.shared_provider_guard_sha256 ?? null, wireRecovery:p.wire_recovery ?? null,
    modelConcurrency:p.model_request_concurrency ?? null};
  return {taskId, trial:root, attempt:exit.attempt_id, score,...usage, config, environment:{image,checksum:result.task_checksum}, events, resultId:result.id, leases:requests.map(e=>e.lease)};
}
