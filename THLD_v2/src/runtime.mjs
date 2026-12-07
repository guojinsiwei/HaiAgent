import { TerminalSieve, EvidenceVault, actionIdentity, mutatesWorkspace } from './filter.mjs';
import { GoalLedger, ArtifactLedger, HypothesisLedger, inferArtifactKeys, memorySnapshot } from './memory.mjs';
import { Workflow, DEFAULT_POLICY } from './policy.mjs';
import { exactObject, nonempty, parseJsonObject, stableJson } from './util.mjs';

const PLANNER_SYSTEM = `You are the THLD planner for a terminal task. The runtime owns task obligations, artifact versions, evidence and route identity. Propose one falsifiable semantic route. Do not claim success and do not invent observations. Return exactly one JSON object: {"route":{"obligation":"existing goal ID","claim":"hypothesis","test":"discriminating experiment","expected":"information gained"},"goalOperations":[bounded goal operations]}. Goal operations may add subgoals or change dependencies; they never delete or replace G0.`;
const MONITOR_SYSTEM = `You are the THLD monitor. Classify the latest supplied terminal evidence against the active route and obligations. Output only {"routeOutcome":"supported|refuted|inconclusive","progress":boolean,"replan":boolean,"reason":"specific evidence-based reason","goalOperations":[status operations]}. A done status needs real evidence IDs. Do not infer official success.`;
const CRITIC_SYSTEM = `You are the independent THLD critic. Check the original task against public terminal evidence. Planner and Solver claims are untrusted. Output only {"accept":boolean,"evidence":[evidence IDs],"checks":[{"obligation":"goal ID","satisfied":boolean,"evidence":[evidence IDs],"reason":"specific public fact"}]}. Accept only when every supplied obligation is checked with current evidence. Official benchmark success remains external.`;

const GOAL_PROTOCOL = `goalOperations is an array of at most 16 operations, or []. Allowed exact objects:
{"op":"add","parent":"G0","text":"subgoal text","requires":[]}
{"op":"dependencies","id":"existing non-root goal ID","requires":["existing goal ID"]}
{"op":"status","id":"existing goal ID","status":"pending|active|done|blocked","evidence":["real evidence ID"]}
The planner may use add and dependencies only. The monitor may use status only. Use actual enum values, never the pipe-separated description. Runtime assigns new goal IDs. Do not invent IDs. done requires observed evidence; G0 cannot be blocked. No extra fields. At most 2000 characters per goal text. Do not add already existing goals.`;

export function normalizeGoalOperations(operations) {
  if (!Array.isArray(operations) || operations.length > 16) throw new Error('goalOperations must have at most 16 entries');
  return operations.map(operation => {
    if (operation?.op !== 'add_subgoal') return operation;
    const keys = Object.keys(operation);
    if (keys.some(key => !['op', 'parent', 'text', 'requires'].includes(key))) throw new Error('unsupported add_subgoal fields');
    return { ...operation, op: 'add', requires: operation.requires ?? [] };
  });
}

function validatePlanner(value, goals, evidenceExists) {
  exactObject(value, ['route', 'goalOperations'], 'planner reply');
  exactObject(value.route, ['obligation', 'claim', 'test', 'expected'], 'planner route');
  if (!goals.get(value.route.obligation)) throw new Error('planner route cites unknown obligation');
  for (const key of ['claim', 'test', 'expected']) nonempty(value.route[key], `route ${key}`, 3000);
  value.goalOperations = normalizeGoalOperations(value.goalOperations);
  if (value.goalOperations.some(operation => !['add', 'dependencies'].includes(operation?.op))) throw new Error('planner may only add goals or change dependencies');
  new GoalLedger(goals.task, goals.snapshot()).revise(value.goalOperations, evidenceExists);
  return value;
}

function validateMonitor(value) {
  exactObject(value, ['routeOutcome', 'progress', 'replan', 'reason', 'goalOperations'], 'monitor reply');
  if (!['supported', 'refuted', 'inconclusive'].includes(value.routeOutcome)) throw new Error('invalid route outcome');
  if (typeof value.progress !== 'boolean' || typeof value.replan !== 'boolean') throw new TypeError('monitor booleans required');
  nonempty(value.reason, 'monitor reason', 3000);
  if (!Array.isArray(value.goalOperations) || value.goalOperations.some(op => op?.op !== 'status')) throw new Error('monitor may only update goal status');
  return value;
}

function validateCritic(value, obligations, vault) {
  exactObject(value, ['accept', 'evidence', 'checks'], 'critic reply');
  if (typeof value.accept !== 'boolean' || !Array.isArray(value.evidence) || !Array.isArray(value.checks)) throw new TypeError('invalid critic fields');
  if (value.evidence.some(id => !vault.has(id))) throw new Error('critic cites unknown evidence');
  const expected = new Set(obligations.map(goal => goal.id));
  const seen = new Set();
  for (const check of value.checks) {
    exactObject(check, ['obligation', 'satisfied', 'evidence', 'reason'], 'critic check');
    if (!expected.has(check.obligation) || seen.has(check.obligation)) throw new Error('critic checks must cover each obligation exactly once');
    seen.add(check.obligation);
    if (typeof check.satisfied !== 'boolean' || !Array.isArray(check.evidence) || check.evidence.some(id => !vault.has(id))) throw new Error('invalid critic evidence');
    nonempty(check.reason, 'critic reason', 2000);
    if (check.satisfied && !check.evidence.length) throw new Error('positive critic check needs evidence');
  }
  if (seen.size !== expected.size) throw new Error('critic omitted obligations');
  if (value.accept && (value.checks.some(check => !check.satisfied) || !value.evidence.length)) throw new Error('critic acceptance lacks evidence');
  return value;
}

export class ExplorationKernel {
  constructor({ task, workflow = DEFAULT_POLICY, complete, record = () => {}, vault, sieve, state = null } = {}) {
    this.task = nonempty(task, 'task', 100000);
    this.workflow = workflow instanceof Workflow ? workflow : new Workflow(workflow);
    if (typeof complete !== 'function') throw new TypeError('complete callback required');
    this.complete = complete;
    this.record = record;
    this.vault = vault ?? new EvidenceVault();
    this.sieve = sieve ?? new TerminalSieve({ vault: this.vault });
    if (this.sieve.vault !== this.vault) throw new Error('sieve and kernel must share one evidence vault');
    if (state && (state.schema !== 1 || state.task !== this.task || state.workflowId !== this.workflow.identity)) throw new Error('kernel snapshot identity mismatch');
    this.goals = new GoalLedger(this.task, state?.goals);
    this.artifacts = new ArtifactLedger(state?.artifacts);
    this.hypotheses = new HypothesisLedger(state?.hypotheses);
    this.recent = (state?.recent ?? []).map(frame => Object.freeze(structuredClone(frame)));
    if (this.recent.some(frame => !this.vault.has(frame.evidence))) throw new Error('kernel snapshot cites missing evidence');
    this.sieve.previous = this.recent.at(-1) ?? this.sieve.previous;
    this.pending = new Map();
    this.actionFacts = new Map(state?.actionFacts ?? []);
    this.interventions = [...(state?.interventions ?? [])];
    this.phase = state?.phase ?? 'boot';
    this.trigger = state?.trigger ?? 'begin';
    this.epoch = state?.epoch ?? 0;
    this.noInformation = state?.noInformation ?? 0;
    this.noProgress = state?.noProgress ?? 0;
    this.deniedRepeats = state?.deniedRepeats ?? 0;
    this.status = structuredClone(state?.status ?? { state: 'running', reason: null, epoch: 0 });
    if (!['running', 'stopped', 'submitted'].includes(this.status.state)) throw new Error('invalid kernel status snapshot');
    if (this.status.state === 'submitted') throw new Error('submitted kernel cannot be resumed');
  }

  emit(event, fields = {}) { this.record({ event, at: new Date().toISOString(), ...fields }); }

  async role(role, system, payload, validate, maxTokens = 2048, signal) {
    let correction = null;
    for (let attempt = 0; attempt < 3; attempt++) {
      // Provider failures and shared budget exhaustion propagate without replay.
      const text = await this.complete({ role, system: `${system}\n${GOAL_PROTOCOL}`, prompt: stableJson({ ...payload, ...(correction ? { correction } : {}) }), maxTokens, signal });
      try {
        const value = validate(parseJsonObject(text, `${role} reply`));
        this.emit('role', { role, payload, value, attempt });
        return value;
      } catch (error) {
        correction = { error: error.message, previousReply: text.slice(0, 12000), instruction: 'Correct the JSON protocol using the exact schema above. Keep the proposed task route and real evidence. Return one JSON object.' };
        this.emit('protocol_rejected', { role, attempt, ...correction });
      }
    }
    // Invalid auxiliary output cannot terminate an otherwise runnable solver.
    this.emit('protocol_fallback', { role, error: correction.error });
    if (role === 'planner') return { route: { obligation: 'G0', claim: 'Inspect the current workspace to identify the next unsatisfied task requirement.', test: 'Inspect relevant task files and perform a public discriminating check.', expected: 'Concrete evidence for the next implementation step.' }, goalOperations: [] };
    if (role === 'monitor') return { routeOutcome: 'inconclusive', progress: false, replan: true, reason: 'Monitor protocol invalid; inspect evidence and choose a new route.', goalOperations: [] };
    return { accept: false, evidence: [], checks: payload.obligations.map(goal => ({ obligation: goal.id, satisfied: false, evidence: [], reason: 'Critic protocol invalid; obtain clear public validation evidence.' })) };
  }

  planningState() {
    const snapshot = memorySnapshot(this.goals, this.artifacts, this.hypotheses);
    return {
      originalTask: this.task,
      obligations: snapshot.obligations,
      artifacts: snapshot.artifacts,
      activeRoute: snapshot.route,
      world: snapshot.world,
      recent: this.recent.slice(-this.workflow.signals.maxRecentFrames).map(frame => ({
        id: frame.id, evidence: frame.evidence, action: frame.action, outcome: frame.facts.outcome,
        tests: frame.facts.tests, errors: frame.facts.errors.slice(0, 4), paths: frame.facts.paths.slice(0, 6), informative: frame.informative
      }))
    };
  }

  async plan(reason, signal) {
    const payload = { ...this.planningState(), reason, strategy: this.workflow.strategy('planner') };
    const reply = await this.role('planner', PLANNER_SYSTEM, payload, value => validatePlanner(value, this.goals, id => this.vault.has(id)), 2048, signal);
    if (reply.goalOperations.length) this.goals.revise(reply.goalOperations, id => this.vault.has(id));
    const obligation = this.goals.get(reply.route.obligation);
    const route = this.hypotheses.open({ obligation: `${obligation.id}: ${obligation.text}`, claim: reply.route.claim, discriminatingTest: reply.route.test, expected: reply.route.expected });
    this.epoch++;
    this.status.epoch = this.epoch;
    this.phase = 'active';
    this.trigger = 'advance';
    this.noInformation = 0;
    this.noProgress = 0;
    this.interventions.length = 0;
    this.emit('route_opened', { reason, route, epoch: this.epoch });
  }

  async monitor(reason, signal) {
    if (!this.recent.length || !this.hypotheses.active()) return { replan: true, reason: 'missing route evidence' };
    const payload = { ...this.planningState(), reason, strategy: this.workflow.strategy('monitor'), latestEvidence: this.recent.at(-1).evidence };
    const reply = await this.role('monitor', MONITOR_SYSTEM, payload, value => {
      validateMonitor(value);
      new GoalLedger(this.task, this.goals.snapshot()).revise(value.goalOperations, id => this.vault.has(id));
      return value;
    }, 1536, signal);
    this.hypotheses.close(reply.routeOutcome, this.recent.at(-1).evidence);
    if (reply.goalOperations.length) this.goals.revise(reply.goalOperations, id => this.vault.has(id));
    if (reply.progress) this.noProgress = 0;
    const replan = reply.replan || reply.routeOutcome === 'refuted';
    this.emit('route_reviewed', { ...reply, reason });
    return { ...reply, replan };
  }

  async beforeStep({ signal } = {}) {
    if (this.status.state !== 'running') return this.panel();
    if (this.phase === 'boot') await this.plan('initial semantic route', signal);
    else if (this.trigger === 'diagnose' || this.trigger === 'replan') {
      const reason = this.interventions.at(-1) ?? `${this.trigger} threshold reached`;
      const review = await this.monitor(reason, signal);
      if (this.trigger === 'replan' || review.replan) await this.plan(review.reason ?? reason, signal);
      else this.trigger = 'advance';
    }
    return this.panel();
  }

  admit({ id, tool, args = {}, cwd = '.' }) {
    if (this.status.state !== 'running') return { allow: false, reason: `THLD state is ${this.status.state}` };
    if (!id || this.pending.has(id)) throw new Error('unique tool call id required');
    const action = actionIdentity(tool, args, cwd);
    const world = this.artifacts.worldKey();
    const command = String(args.command ?? args.cmd ?? args.script ?? '');
    const asynchronous = /\b(?:sleep|tail\s+-f|watch|jobs|ps|curl|wget)\b/i.test(command);
    const decision = this.hypotheses.admit(action, world, { asynchronous, maxRepeats: this.workflow.signals.sameExperiment });
    if (!decision.allow) {
      this.deniedRepeats++;
      const reason = `${decision.reason}; action=${action}, world=${world}. Use changed artifacts, changed inputs, or a discriminating experiment.`;
      this.interventions.push(reason);
      this.trigger = 'replan';
      this.emit('experiment_denied', { id, tool, action, world, reason });
      return { allow: false, reason };
    }
    this.pending.set(id, { action, world, tool, args: structuredClone(args), cwd, epoch: this.epoch, repeats: decision.repeats });
    this.emit('experiment_admitted', { id, tool, action, world, epoch: this.epoch });
    return { allow: true, intervention: decision.reason ?? null };
  }

  observe({ id, tool, args = {}, cwd = '.', text = '', isError = false, exitCode = null, timedOut = false, durationMs = null }) {
    const admitted = this.pending.get(id);
    if (!admitted) throw new Error('tool result lacks matching admission');
    this.pending.delete(id);
    const frame0 = this.sieve.observe({ tool, args, cwd, text, isError, exitCode, timedOut, durationMs });
    const priorFact = this.actionFacts.get(admitted.action);
    const informative = priorFact !== frame0.factDigest;
    this.actionFacts.set(admitted.action, frame0.factDigest);
    const frame = Object.freeze({ ...frame0, informative, epoch: admitted.epoch });
    const keys = inferArtifactKeys(tool, args, frame);
    if (frame.mutating && frame.facts.outcome === 'ok') this.artifacts.noteCandidate(keys.length ? keys : [`workspace:${cwd}`], frame.evidence, `${admitted.action}:${frame.factDigest}`);
    else if (!frame.mutating && frame.facts.outcome !== 'timeout') this.artifacts.confirm(keys, frame.evidence);
    this.hypotheses.record({ action: admitted.action, world: admitted.world, evidence: frame.evidence, informative, outcome: frame.facts.outcome === 'timeout' ? 'uncertain' : 'observed' });
    this.recent.push(frame);
    this.recent = this.recent.slice(-this.workflow.signals.maxRecentFrames);
    this.noInformation = informative ? 0 : this.noInformation + 1;
    const progress = frame.mutating && frame.facts.outcome === 'ok' || Object.keys(frame.facts.tests).length > 0 && !frame.facts.tests.failed;
    this.noProgress = progress ? 0 : this.noProgress + 1;
    if (this.noInformation >= this.workflow.signals.noInformation || this.noProgress >= this.workflow.signals.noObligationProgress) this.trigger = 'replan';
    else if (frame.facts.outcome !== 'ok') this.trigger = 'diagnose';
    else this.trigger = 'advance';
    this.emit('observation', { id, frame: { ...frame, preview: undefined }, worldBefore: admitted.world, worldAfter: this.artifacts.worldKey() });
    return this.sieve.render(frame);
  }

  async beforeFinish({ answer = '', signal } = {}) {
    if (this.status.state !== 'running') return null;
    const obligations = this.goals.list().filter(goal => goal.root || !this.goals.list().some(other => other.parent === goal.id));
    const payload = { originalTask: this.task, obligations, answer: String(answer).slice(0, 8000),
      evidence: this.recent.map(frame => ({ id: frame.evidence, outcome: frame.facts.outcome, tests: frame.facts.tests, errors: frame.facts.errors, paths: frame.facts.paths })),
      strategy: this.workflow.strategy('critic') };
    const verdict = await this.role('critic', CRITIC_SYSTEM, payload, value => validateCritic(value, obligations, this.vault), 3072, signal);
    if (verdict.accept) {
      this.status = { state: 'submitted', reason: 'independent public-evidence review accepted', epoch: this.epoch, evidence: verdict.evidence };
      this.phase = 'submitted';
      this.emit('completion_review', verdict);
      return null;
    }
    const gaps = verdict.checks.filter(check => !check.satisfied).map(check => `${check.obligation}: ${check.reason}`);
    this.trigger = 'replan';
    this.phase = 'active';
    const message = `Completion was rejected by independent review. Continue solving. Unresolved checks: ${gaps.join(' | ')}`;
    this.interventions.push(message);
    this.emit('completion_review', verdict);
    return message;
  }

  readEvidence(id, options) { return this.vault.read(id, options); }

  snapshot() {
    return { schema: 1, task: this.task, workflowId: this.workflow.identity, status: structuredClone(this.status), phase: this.phase, trigger: this.trigger,
      epoch: this.epoch, noInformation: this.noInformation, noProgress: this.noProgress, deniedRepeats: this.deniedRepeats,
      interventions: [...this.interventions], actionFacts: [...this.actionFacts], goals: this.goals.snapshot(), artifacts: this.artifacts.snapshot(), hypotheses: this.hypotheses.snapshot(),
      recent: this.recent.map(frame => structuredClone(frame)) };
  }

  checkpoint() {
    return stableJson({ originalTask: this.task, workflow: this.workflow.identity, status: this.status,
      memory: memorySnapshot(this.goals, this.artifacts, this.hypotheses),
      recent: this.recent.map(frame => ({ id: frame.id, evidence: frame.evidence, facts: frame.facts, informative: frame.informative })) });
  }

  panel() {
    const route = this.hypotheses.active();
    return ['THLD semantic state (runtime-owned; evidence IDs refer to real terminal receipts):', stableJson({
      epoch: this.epoch,
      trigger: this.trigger,
      route,
      pendingObligations: this.goals.pending().map(goal => ({ id: goal.id, text: goal.root ? '[original task in immutable user message]' : goal.text, requires: goal.requires })),
      artifacts: this.artifacts.list().slice(-12).map(({ key, version, confirmed }) => ({ key, version, confirmed })),
      latest: this.recent.at(-1) ? { evidence: this.recent.at(-1).evidence, outcome: this.recent.at(-1).facts.outcome, informative: this.recent.at(-1).informative } : null,
      instruction: this.workflow.strategy('solver')
    })].join('\n');
  }
}

export { Workflow, DEFAULT_POLICY, EvidenceVault, TerminalSieve };
