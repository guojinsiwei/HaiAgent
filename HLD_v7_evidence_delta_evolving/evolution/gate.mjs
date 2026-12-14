// Read the operator-owned Harbor export. Every pair names trial directories;
// input scores, token totals and claims of a successful intervention are ignored.
import {createHash} from 'node:crypto';
import {existsSync, readFileSync, readdirSync, realpathSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual as equal} from 'node:util';
import {createPolicy, loadRoutePolicy} from '../src/route-evolution.mjs';

const read = file => JSON.parse(readFileSync(file, 'utf8'));
const lines = file => readFileSync(file, 'utf8').split(/\r?\n/).filter(Boolean).map(s => JSON.parse(s));
const sha = value => createHash('sha256').update(value).digest('hex');
const present = value => typeof value === 'string' && value.trim().length > 0;
function requireThat(ok, reason) { if (!ok) throw Error(reason); }

// DeepSeek and GPT record physical requests and final usage in different native journals.
function usage(live, model) {
  const leases = new Map();
  const route = lines(path.join(live, 'route.jsonl'));
  const isGpt = existsSync(path.join(live, 'gpt-settlement.jsonl'));
  const raw = isGpt ? route : lines(path.join(live, 'provider-events.jsonl'));
  const shapes = route.filter(r => r.event === (isGpt ? 'request' : 'request_shape'));
  requireThat(shapes.length && shapes.every(r => r.model === model), 'actual request model mismatch');
  for (const r of raw.filter(r => r.event === 'request')) {
    requireThat(present(r.lease) && !leases.has(r.lease), 'absent or repeated physical request');
    leases.set(r.lease, {tokens:null, settled:false});
  }
  const settlements = isGpt ? lines(path.join(live, 'gpt-settlement.jsonl')) :
    raw.filter(r => r.event === 'settlement_attempt');
  for (const r of settlements) {
    const lease = leases.get(r.lease);
    requireThat(lease && lease.tokens === null, 'missing request or repeated usage');
    if (isGpt) {
      requireThat(r.model === model && r.status === 'completed' && !r.rejected, 'invalid GPT settlement');
      const u = r.provider_usage;
      requireThat(u && Number.isSafeInteger(u.input_tokens) && u.input_tokens >= 0 &&
        Number.isSafeInteger(u.output_tokens) && u.output_tokens >= 0, 'missing GPT usage');
      lease.tokens = u.input_tokens + u.output_tokens;
      if (u.total_tokens != null) requireThat(u.total_tokens === lease.tokens, 'GPT usage mismatch');
      lease.settled = true;
    } else {
      requireThat(r.usage_known === true, 'unknown provider usage');
      lease.tokens = r.tokens;
    }
    requireThat(Number.isSafeInteger(lease.tokens) && lease.tokens >= 0, 'invalid token count');
  }
  if (!isGpt) for (const r of raw.filter(r => r.event === 'settlement_accepted')) {
    const lease = leases.get(r.lease);
    requireThat(lease && !lease.settled, 'invalid settlement acknowledgment');
    lease.settled = true;
  }
  requireThat(leases.size && [...leases.values()].every(r => r.settled && r.tokens !== null),
    'physical request without known settlement');
  return [...leases.values()].reduce((sum,r) => sum + r.tokens, 0);
}

function sourceMatches(loaded, frozen) {
  const frozenModules = {
    'full-integration.mjs':'17c01ae17c47621c80ed66c64893a3fa58ec24a2498050067d781b64534e1404',
    'full-task.mjs':'ec9a6bae815e04934e4e571f56ad78d908df45a1cdf93121168354663fe9d0df',
    'plugin.mjs':'3394f561bc03f0bad94febdb43e85e2f8dd9f0da2428bedcac98fd71c787f198'
  };
  return Object.entries(frozenModules).every(([name,hash]) =>
    loaded?.[name] === (frozen ? hash : sha(readFileSync(new URL('../src/'+name,import.meta.url)))));
}

function executionReceipt(live, taskId, policyId, changes) {
  const loaded = read(path.join(live, 'loaded-candidate.json')).loaded;
  requireThat(sourceMatches(loaded,false) || (policyId === null && sourceMatches(loaded,true)), 'wrong loaded Delta modules');
  const kz = path.join(live, 'kz');
  const journals = readdirSync(kz).filter(f => f.endsWith('.jsonl'));
  requireThat(journals.length === 1, 'expected one task session');
  const journal = journals[0], events = lines(path.join(kz,journal));
  const state = read(path.join(kz,journal.slice(0,-1)));
  requireThat(present(state.session) && present(state.configId) && events.length &&
    events.every(r => r.session === state.session), 'mismatched session receipt');
  const contexts = events.filter(r => r.event === 'route_evolution_context');
  const pin = state.full?.routeEvolutionPin;
  if (policyId === null) {
    requireThat(!pin && contexts.every(r => r.status === 'disabled' && r.policy_id === null) &&
      !events.some(r => r.event === 'route_evolution_decision'), 'baseline exposed to a policy');
  } else {
    const moduleHash = sha(readFileSync(new URL('../src/route-evolution.mjs',import.meta.url)));
    requireThat(pin?.policy_id === policyId && pin.task_id === taskId && contexts.length &&
      contexts.every(r => r.policy_id === policyId && r.status === 'enabled' &&
        r.evolution_module_sha256 === moduleHash), 'policy not loaded for this task or source mismatch');
  }
  let eligible = null;
  const actions = new Map(), evidenced = new Map(), observations = new Map();
  for (const r of events) {
    // A later choice of the same route can supersede the earlier advice.
    if (r.event === 'semantic_planner_started') eligible = null;
    if (r.event === 'route_evolution_decision') {
      requireThat(r.policy_id === policyId, 'foreign policy decision');
      eligible = changes.some(x => x.trigger === r.trigger && x.axis === r.preferred_axis &&
        x.axis === r.selected_axis) && r.hint_id === policyId.slice(0,12)+'/'+r.trigger ? r.route_id : null;
    }
    if (eligible && r.event === 'semantic_route_action' && r.route_id === eligible && present(r.callId)) {
      actions.set(r.callId, eligible);
    }
    if (r.event === 'outcome' || r.event === 'background_job_evidence') {
      const e = r.evidence, route = actions.get(r.callId ?? r.originCallId);
      if (route && e?.callId === (r.callId ?? r.originCallId) && e.semanticRoute === route &&
        present(e.id) && e.executed === true && e.complete === true && !r.nativeError && !e.nativeToolError &&
        (!e.jobStage || e.jobStage === 'final')) evidenced.set(e.id,route);
    }
    if (r.event === 'semantic_route_observation' && present(r.evidence_id) && present(r.route_id) &&
      r.complete === true) observations.set(r.evidence_id,r.route_id);
  }
  const observed = [...evidenced].some(([id,route]) => observations.get(id) === route);
  return {configId:state.configId, observed};
}

function trial(directory, taskId, policyId, changes) {
  const root = realpathSync(directory), campaign = path.resolve(root,'../../..');
  const result = read(path.join(root, 'result.json')), live = path.join(root,'agent/live');
  const exit = read(path.join(live,'agent-exit.json')), lifecycle = read(path.join(root,'lifecycle.json'));
  const reward = result.verifier_result?.rewards?.reward;
  requireThat(result.task_name === taskId && result.trial_name === path.basename(root) && present(result.task_checksum) &&
    result.exception_info === null && present(result.finished_at) && typeof reward === 'number' &&
    Number.isFinite(reward) && reward >= 0 && reward <= 1, 'missing or mismatched official score');
  const rewardPath = path.join(root,'verifier','reward.txt');
  const verifierReward = existsSync(rewardPath)
    ? JSON.parse(readFileSync(rewardPath,'utf8').trim()) : read(path.join(root,'verifier','reward.json')).reward;
  requireThat(verifierReward === reward, 'Harbor and verifier scores disagree');
  requireThat(present(exit.attempt_id) && exit.attempt_id === lifecycle.attempt_id &&
    lifecycle.stage === 'cleanup_succeeded' && !(lifecycle.failures?.length), 'invalid lifecycle');
  // A provider outage must never be promoted as a zero-token failure.
  requireThat(!existsSync(path.join(live,'provider-stop.json')) && !existsSync(path.join(live,'budget-stop.json')) &&
    (reward === 1 || exit.exit_code === 0 || exit.stopped_by === 'solver_wall_limit' ||
    (existsSync(path.join(live,'limit-stop.json')) &&
    ['per_task_request_limit','per_task_tool_limit'].includes(read(path.join(live,'limit-stop.json')).reason))),
    'engineering failure or unverified termination');
  const p = read(path.join(campaign,'protocol.json')), b = read(path.join(campaign,'budget-profile.json'));
  const image = read(path.join(root,'agent/image-check.json')).signature;
  const identity = read(path.join(live,'algorithm-identity.json'));
  requireThat(present(p.benchmark) && present(p.commit) && present(p.model) && p.model === b.model &&
    present(p.endpoint) && p.endpoint === b.endpoint && Object.hasOwn(p,'temperature') && Object.hasOwn(p,'thinking') &&
    image?.images && Object.keys(image.images).length > 0, 'missing comparison identity');
  const limits = [b.requests_per_task,b.tools_per_task,b.solver_seconds,b.task_limit_microcny];
  const tokenCaps = [b.input_ceiling_tokens,b.max_output_tokens,b.provider_billed_output_reservation_tokens];
  requireThat([...limits,...tokenCaps].every(n => Number.isSafeInteger(n) && n > 0) &&
    equal(limits,[identity.request_limit,identity.tool_limit,identity.solver_seconds,identity.per_task_cny*1000000]),
    'runtime budget differs from declared budget');
  const receipt = executionReceipt(live, taskId, policyId, changes);
  const config = {benchmark:p.benchmark,commit:p.commit,model:p.model,endpoint:p.endpoint,temperature:p.temperature,
    thinking:p.thinking,limits,tokenCaps,
    image,taskChecksum:result.task_checksum,configId:receipt.configId};
  return {root,attempt:exit.attempt_id,score:reward,tokens:usage(live,p.model),observed:receipt.observed,config};
}

/** Reject missing evidence by throwing; return a non-acceptance for a valid, inferior candidate. */
export function assessCandidate(candidate, manifest, baseDir, parentPolicy = null) {
  requireThat(candidate?.stage === 'candidate' && equal(candidate,createPolicy(candidate)), 'invalid candidate');
  if (!parentPolicy && manifest.parentPolicy) parentPolicy = loadRoutePolicy(path.resolve(baseDir,manifest.parentPolicy));
  requireThat((parentPolicy?.id ?? null) === candidate.parentId &&
    (!parentPolicy || (parentPolicy.stage === 'active' && equal(parentPolicy,createPolicy(parentPolicy)) &&
    parentPolicy.excludedTaskIds.every(t => candidate.excludedTaskIds.includes(t)))), 'invalid policy lineage');
  requireThat(manifest.schema === 1 && manifest.split === 'validation' &&
    Array.isArray(manifest.pairs) && manifest.pairs.length, 'empty or invalid validation manifest');
  const changes = candidate.rules.filter(r => !parentPolicy?.rules.some(p => equal(p,r)));
  const tasks = new Set(), attempts = new Set(), rows = [];
  for (const pair of manifest.pairs) {
    const id = pair.taskId;
    requireThat(present(id) && !tasks.has(id) && !candidate.excludedTaskIds.includes(id), 'non-heldout or duplicate task');
    tasks.add(id);
    const old = trial(path.resolve(baseDir,pair.parent), id,candidate.parentId,[]);
    const next = trial(path.resolve(baseDir,pair.candidate), id,candidate.id,changes);
    requireThat(equal(old.config,next.config), 'unmatched task, model, environment or budget');
    for (const run of [old,next]) {
      requireThat(!attempts.has(run.attempt), 'attempt reused');
      attempts.add(run.attempt);
    }
    rows.push({taskId:id,parentScore:old.score,candidateScore:next.score,parentTokens:old.tokens,
      candidateTokens:next.tokens,observed:next.observed,parentAttempt:old.attempt,candidateAttempt:next.attempt});
  }
  const tokens = rows.reduce((a,r) => [a[0]+r.parentTokens,a[1]+r.candidateTokens],[0,0]);
  requireThat(tokens.every(Number.isSafeInteger), 'invalid aggregate tokens');
  const reason = rows.some(r => r.candidateScore < r.parentScore) ? 'official_score_regressed' :
    !rows.some(r => r.observed) ? 'changed_advice_not_executed' :
    rows.some(r => r.candidateScore > r.parentScore) ? 'official_score_improved' :
    tokens[1] < tokens[0] ? 'same_scores_fewer_tokens' : 'no_improvement';
  return {accepted:['official_score_improved','same_scores_fewer_tokens'].includes(reason),
    reason,validationTaskIds:[...tasks],tokens,rows};
}
