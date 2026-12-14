import {createHash} from 'node:crypto';
import {existsSync, readFileSync, readdirSync, realpathSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {assertCandidate} from './propose.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const read = file => JSON.parse(readFileSync(file, 'utf8'));
const lines = file => readFileSync(file, 'utf8').split(/\r?\n/u).filter(Boolean).map(s => JSON.parse(s));
const text = s => typeof s === 'string' && s.trim().length > 0;
const count = n => Number.isSafeInteger(n) && n >= 0;
const hash = s => createHash('sha256').update(s).digest('hex');
function check(ok, message) { if (!ok) throw new Error(message); }

export function validationId(parentId, candidateId, taskIds) {
  check([parentId, candidateId].every(id => /^[a-f0-9]{64}$/u.test(id)) && parentId !== candidateId,
    'invalid evaluation workflow IDs');
  check(Array.isArray(taskIds) && taskIds.length &&
    taskIds.every(id => typeof id === 'string' && /^[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,255}$/u.test(id)) &&
    new Set(taskIds).size === taskIds.length,
    'invalid or duplicate validation task IDs');
  return hash(JSON.stringify([parentId, candidateId, taskIds]));
}

// The two provider adapters have distinct native settlement protocols. Every
// physical request, including a transport retry, belongs in the token total.
function usage(live, model, admittedRequests) {
  const route = lines(path.join(live, 'route.jsonl'));
  const gpt = existsSync(path.join(live, 'gpt-settlement.jsonl'));
  const provider = gpt ? route : lines(path.join(live, 'provider-events.jsonl'));
  const requests = provider.filter(r => r.event === 'request');
  const shapes = route.filter(r => r.event === (gpt ? 'request' : 'request_shape'));
  check(shapes.length > 0 && shapes.every(r => r.model === model), 'actual request model mismatch');
  const pending = new Map();
  for (const {lease} of requests) {
    check(text(lease) && !pending.has(lease), 'duplicate or missing physical request ID');
    pending.set(lease, {tokens: null, settled: false});
  }
  const settlements = gpt ? lines(path.join(live, 'gpt-settlement.jsonl'))
    : provider.filter(r => r.event === 'settlement_attempt');
  for (const row of settlements) {
    const request = pending.get(row.lease);
    check(request && request.tokens === null, 'unknown or duplicate settlement');
    if (gpt) {
      const u = row.provider_usage;
      check(row.model === model && row.status === 'completed' && !row.rejected &&
        count(u?.input_tokens) && count(u?.output_tokens), 'invalid GPT usage');
      request.tokens = u.input_tokens + u.output_tokens;
      check(u.total_tokens == null || u.total_tokens === request.tokens, 'GPT usage mismatch');
      request.settled = true;
    } else {
      check(row.usage_known === true && count(row.tokens), 'unknown provider usage');
      request.tokens = row.tokens;
    }
  }
  if (!gpt) for (const row of provider.filter(r => r.event === 'settlement_accepted')) {
    const request = pending.get(row.lease);
    check(request && !request.settled, 'unexpected settlement acknowledgment');
    request.settled = true;
  }
  check(requests.length >= Math.max(admittedRequests, shapes.length) && [...pending.values()].every(r => r.settled && count(r.tokens)),
    'incomplete physical request settlement');
  const total = [...pending.values()].reduce((sum, row) => sum + row.tokens, 0);
  check(Number.isSafeInteger(total) && total > 0, 'missing or invalid total usage');
  return total;
}

function observedWorkflow(live, snapshot, taskId, rosterId, changedTrigger, expectedSource) {
  const kz = path.join(live, 'kz');
  const sessions = readdirSync(kz).filter(f => f.endsWith('.jsonl'));
  check(sessions.length === 1, 'expected exactly one task session');
  const journal = path.join(kz, sessions[0]), checkpoint = journal.slice(0, -1);
  check(!existsSync(checkpoint + '.txn'), 'uncommitted task checkpoint');
  const state = read(checkpoint), events = lines(journal);
  check(text(state.session) && text(state.configId) && events.length > 0 &&
    events.every(row => row.session === state.session), 'invalid session identity');
  const pins = events.filter(r => r.event === 'delta2_workflow_loaded');
  check(pins.length > 0 && pins.every(r => r.workflowId === snapshot.id && r.taskId === taskId &&
    r.validationId === rosterId && r.engineHash === expectedSource.engineHash &&
    r.sourceHash === expectedSource.sourceHash && text(r.baseConfigId) && r.baseConfigId === pins[0].baseConfigId &&
    ['workflowId','baseConfigId','taskId','validationId','sourceHash','engineHash'].every(k => state.workflowPin?.[k] === r[k])),
  'workflow, source, task or predeclared validation roster not loaded');
  const actionRoutes = new Map(), outcomes = new Set(), observations = new Set(), selections = new Set();
  const nodeToRole = {propose:'delta2_propose',compare:'delta2_compare',plan:'semantic_planner'};
  let eligible = null, completedRoles = [], inPlan = null, loaded = false, admittedRequests = 0;
  for (const row of events) {
    if (row.event === 'delta2_workflow_loaded') { loaded = true; eligible = null; }
    if (row.event === 'request_admitted') { check(loaded, 'unregistered model request'); admittedRequests++; }
    if (row.event === 'semantic_planner_started') {
      check(loaded, 'unregistered planner invocation');
      eligible = null;
      inPlan = row.trigger?.kind;
      completedRoles = [];
    }
    if (row.event === 'request_completed' && row.completed &&
        Object.values(nodeToRole).includes(row.role)) completedRoles.push(row.role);
    if (row.event === 'delta2_workflow_executed') {
      const stages = snapshot.workflow.branches[row.trigger] ?? ['plan'];
      check(row.workflowId === snapshot.id && equal(row.nodes, stages) && text(row.routeId) &&
        row.trigger === inPlan && Number.isSafeInteger(row.revision) && row.revision > 0 &&
        equal(completedRoles, stages.map(n => nodeToRole[n])), 'executed workflow missing its metered nodes or loaded graph');
      eligible = row.trigger === changedTrigger ? row : null;
      inPlan = null;
    }
    if ((row.event === 'semantic_route_switched' || row.event === 'semantic_route_selected') &&
        row.source === 'planner') {
      selections.add(JSON.stringify([row.revision,row.to,row.trigger?.kind]));
    }
    if (row.event === 'semantic_route_action' && eligible && row.route_id === eligible.routeId &&
        selections.has(JSON.stringify([eligible.revision,eligible.routeId,eligible.trigger]))) {
      check(text(row.callId) && !actionRoutes.has(row.callId), 'duplicate or absent native action ID');
      actionRoutes.set(row.callId, eligible.routeId);
    }
    if (row.event === 'outcome' || row.event === 'background_job_evidence') {
      const e = row.evidence, callId = row.callId ?? row.originCallId, route = actionRoutes.get(callId);
      if (route && e?.callId === callId && e.semanticRoute === route && text(e.id) &&
          e.executed === true && e.complete === true && !row.nativeError && !e.nativeToolError &&
          (!e.jobStage || e.jobStage === 'final')) outcomes.add(JSON.stringify([route, callId, e.id]));
    }
    if (row.event === 'semantic_route_observation' && row.complete === true && text(row.evidence_id) &&
        actionRoutes.has(row.callId) && actionRoutes.get(row.callId) === row.route_id)
      observations.add(JSON.stringify([row.route_id, row.callId, row.evidence_id]));
  }
  return {baseConfigId: pins[0].baseConfigId, admittedRequests, observed: [...outcomes].some(k => observations.has(k))};
}

function trial(directory, taskId, snapshot, rosterId, changedTrigger, source) {
  const root = realpathSync(directory), campaign = path.resolve(root, '../../..'), live = path.join(root, 'agent/live');
  const result = read(path.join(root, 'result.json')), lifecycle = read(path.join(root, 'lifecycle.json'));
  const exit = read(path.join(live, 'agent-exit.json'));
  const score = result.verifier_result?.rewards?.reward;
  check(result.task_name === taskId && result.trial_name === path.basename(root) && text(result.task_checksum) &&
    result.exception_info === null && text(result.finished_at) && Number.isFinite(score) && score >= 0 && score <= 1,
  'incomplete or mismatched official score');
  const rewardPath = path.join(root, 'verifier/reward.txt');
  const verifierScore = existsSync(rewardPath) ? read(rewardPath) : read(path.join(root, 'verifier/reward.json')).reward;
  check(verifierScore === score, 'verifier and Harbor scores disagree');
  check(text(exit.attempt_id) && exit.attempt_id === lifecycle.attempt_id && lifecycle.stage === 'cleanup_succeeded' &&
    !lifecycle.failures?.length, 'unfinished or mismatched run');
  const stopFile = path.join(live, 'limit-stop.json');
  const normalLimit = existsSync(stopFile) &&
    ['per_task_request_limit','per_task_tool_limit'].includes(read(stopFile).reason);
  check(!['provider-stop.json','budget-stop.json'].some(f => existsSync(path.join(live, f))) &&
    ((exit.exit_code === 0 && !exit.signal && !exit.stopped_by && !exit.timed_out) ||
     exit.stopped_by === 'solver_wall_limit' || normalLimit), 'engineering failure or unverified termination');
  const p = read(path.join(campaign, 'protocol.json')), b = read(path.join(campaign, 'budget-profile.json'));
  const actual = read(path.join(live, 'algorithm-identity.json'));
  const image = read(path.join(root, 'agent/image-check.json')).signature;
  check(p.cross_task_memory === false && text(p.benchmark) && text(p.commit) && text(p.model) && p.model === b.model &&
    text(p.endpoint) && p.endpoint === b.endpoint && Object.hasOwn(p, 'temperature') && Object.hasOwn(p, 'thinking') &&
    image?.images && Object.keys(image.images).length > 0, 'invalid environment or cross-task memory configuration');
  const limits = [b.requests_per_task, b.tools_per_task, b.solver_seconds, b.task_limit_microcny];
  const tokenCaps = [b.input_ceiling_tokens, b.max_output_tokens, b.provider_billed_output_reservation_tokens];
  check([...limits,...tokenCaps].every(n => Number.isSafeInteger(n) && n > 0) &&
    equal(limits, [actual.request_limit,actual.tool_limit,actual.solver_seconds,actual.per_task_cny * 1e6]),
  'missing or mismatched runtime budget');
  check(actual.source_sha256 === hash(readFileSync(new URL('../src/full-integration.mjs', import.meta.url))),
    'host source check mismatch');
  const receipt = observedWorkflow(live, snapshot, taskId, rosterId, changedTrigger, source);
  const config = {benchmark:p.benchmark, commit:p.commit, model:p.model, endpoint:p.endpoint, image,
    checksum:result.task_checksum, temperature:p.temperature, thinking:p.thinking, effort:p.reasoning_effort,
    seed:p.seed, limits, tokenCaps, cliCritic:actual.cli_critic, compactRoles:actual.compact_roles,
    baseConfigId:receipt.baseConfigId};
  return {attempt:exit.attempt_id, score, tokens:usage(live, p.model, receipt.admittedRequests), observed:receipt.observed, config};
}

/** Fail closed on incomplete input; decline an inferior candidate without throwing. */
export function assess(parent, candidate, manifest, baseDir = '.') {
  assertCandidate(parent, candidate);
  check(manifest?.schema === 1 && manifest.split === 'validation' && manifest.parentId === parent.id &&
    manifest.candidateId === candidate.id, 'manifest does not identify this parent and candidate');
  const {taskIds, pairs} = manifest, rosterId = validationId(parent.id, candidate.id, taskIds);
  check(manifest.validationId === rosterId && Array.isArray(pairs) &&
    equal(pairs.map(pair => pair.taskId), taskIds), 'unmatched predeclared validation roster');
  check(taskIds.every(id => !candidate.excludedTaskIds.includes(id)), 'validation task overlaps prior training or validation');
  const source = workflowSourceIdentity(), rows = [], attempts = new Set();
  for (const pair of pairs) {
    const old = trial(path.resolve(baseDir, pair.parent), pair.taskId, parent, rosterId, null, source);
    const next = trial(path.resolve(baseDir, pair.candidate), pair.taskId, candidate, rosterId, candidate.mutation.trigger, source);
    check(equal(old.config, next.config), 'unmatched model, environment, configuration or budgets');
    for (const run of [old, next]) {
      check(!attempts.has(run.attempt), 'reused physical attempt');
      attempts.add(run.attempt);
    }
    rows.push({taskId:pair.taskId, parentAttempt:old.attempt, candidateAttempt:next.attempt,
      parentScore:old.score, candidateScore:next.score, parentTokens:old.tokens,
      candidateTokens:next.tokens, observed:next.observed});
  }
  const tokens = [rows.reduce((s,r) => s+r.parentTokens, 0), rows.reduce((s,r) => s+r.candidateTokens, 0)];
  check(tokens.every(Number.isSafeInteger), 'invalid aggregate token count');
  let reason = 'no_improvement';
  if (rows.some(r => r.candidateScore < r.parentScore)) reason = 'official_score_regressed';
  else if (!rows.some(r => r.observed)) reason = 'changed_workflow_not_executed';
  else if (rows.some(r => r.candidateScore > r.parentScore && r.observed)) reason = 'official_score_improved';
  else if (rows.every(r => r.candidateScore === r.parentScore) && tokens[1] < tokens[0] &&
    rows.filter(r => r.observed).reduce((sum, r) => sum + r.parentTokens - r.candidateTokens, 0) > 0)
    reason = 'same_scores_fewer_tokens';
  const accepted = reason === 'official_score_improved' || reason === 'same_scores_fewer_tokens';
  const active = accepted ? {...candidate, stage:'active', validationTaskIds:[...taskIds].sort(),
    excludedTaskIds:[...new Set([...candidate.excludedTaskIds, ...taskIds])].sort()} : null;
  return {accepted, reason, validationId:rosterId, validationTaskIds:[...taskIds], rows, tokens, active};
}
