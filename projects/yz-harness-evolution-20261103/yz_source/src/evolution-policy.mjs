// A bounded scheduling overlay. It never supplies semantic judgments or edits evidence.
import {createHash} from 'node:crypto';

export const POLICY_KIND = 'defer_productive_route_review';
const check = (ok, message) => { if (!ok) throw new Error(`evolution policy: ${message}`); };
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const exactKeys = (value, keys) => object(value) && Object.keys(value).length === keys.length && keys.every(key => Object.hasOwn(value, key));
const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

export function validateEvolutionPolicy(value) {
  if (value === null || value === undefined) return null;
  check(exactKeys(value, ['schema_version', 'kind', 'max_deferrals', 'scope']), 'unknown or missing policy fields');
  check(value.schema_version === 1 && value.kind === POLICY_KIND, 'unsupported schema or kind');
  check(value.max_deferrals === 1, 'v1 permits exactly one deferred observation frame');
  check(exactKeys(value.scope, ['benchmarks']), 'unknown or missing scope fields');
  const names = value.scope.benchmarks;
  check(Array.isArray(names) && names.length > 0 && names.length <= 16 &&
    names.every(name => typeof name === 'string' && /^[a-z][a-z0-9_]{0,63}$/.test(name)) &&
    new Set(names).size === names.length, 'benchmarks must be distinct explicit identifiers');
  return {schema_version: 1, kind: POLICY_KIND, max_deferrals: 1,
    scope: {benchmarks: [...names].sort()}};
}

export function policyHash(value) {
  const policy = validateEvolutionPolicy(value);
  return policy === null ? null : hash(policy);
}

// Exported for trace diagnostics. The same guards execute inside the real controller.
// A success execution receipt is necessary but never treated as semantic progress.
export function evaluateEligibility(controller, baseline, benchmark, policy = controller.evolution?.policy) {
  const s = controller.state, pending = controller.planner.state.pending;
  const route = controller.planner.active();
  const eid = s.recent.at(-1), row = s.evidence[eid];
  const transition = s.transitions.find(item => item.id === eid);
  const feedback = s.feedback.at(-1);
  const deny = reason => ({eligible: false, reason, evidence_id: eid ?? null, route_id: route?.id ?? null});
  if (!policy || !policy.scope.benchmarks.includes(benchmark)) return deny('outside_scope');
  if (s.halted || s.pendingAction) return deny('halted_or_pending_action');
  if (!baseline.plan || pending?.kind !== 'route_window') return deny('not_periodic_planning');
  if (!s.contractReady || baseline.contract) return deny('contract_unready');
  if (!controller.adaptiveRecovery) return deny('semantic_feedback_unavailable');
  if (controller.verification.state.phase !== 'solving' || controller.verification.active()) return deny('verification_active');
  if (s.completionCandidate || s.proposedAnswer || s.review || s.completionAudit) return deny('completion_pending');
  if (s.loopCandidate && s.loopCandidate.step >= s.lastPlan) return deny('loop_unresolved');
  if (Object.keys(s.activeRoleErrors).length || Object.keys(s.goalIssues).length || s.recoveryItems.some(item => item.status === 'pending'))
    return deny('unresolved_issue');
  if (controller.controls?.needsPlan() || controller.controls?.state.activeExperiment ||
      controller.routeExecution?.pending() || controller.routeExecution?.needsReview() ||
      controller.routeExecution?.active()?.replan_requested) return deny('control_review_required');
  if (!route || !row || row.semanticRoute !== route.id || !row.complete || row.executed !== true ||
      !Array.isArray(row.frame_ids) || row.frame_ids.at(-1) !== s.current ||
      !transition || transition.after !== s.current || transition.before !== row.frame_ids[0] ||
      row.frame_ids.length !== 2 || !s.frames.some(frame => frame.id === s.current && frame.step === s.step)) return deny('evidence_not_current');
  if (row.receipt_status !== 'success' || transition.receipt?.status !== 'success') return deny('execution_unconfirmed');
  if (s.lastMonitor !== s.step || feedback?.role !== 'monitor' || feedback.step !== s.step ||
      feedback.verdict !== 'progress' || feedback.latest_action?.outcome !== 'effective' ||
      feedback.latest_action.evidence_id !== eid || !feedback.evidence_ids?.includes(eid)) return deny('progress_not_current');
  return {eligible: true, reason: 'current_monitor_supports_productive_route', evidence_id: eid, route_id: route.id};
}

export class EvolutionScheduler {
  constructor(controller, {policy, mode = 'shadow', benchmark = null}) {
    this.policy = validateEvolutionPolicy(policy);
    check(['shadow', 'enforce'].includes(mode), 'mode must be shadow or enforce');
    check(benchmark === null || typeof benchmark === 'string', 'invalid benchmark');
    this.mode = mode; this.benchmark = benchmark;
    this.hash = policyHash(this.policy);
    const old = controller.state.harnessEvolution;
    if (old) {
      check(old.schema_version === 1 && old.policy_hash === this.hash && old.mode === mode && old.benchmark === benchmark,
        'checkpoint policy, mode or benchmark mismatch');
      check(typeof old.must_plan === 'boolean' && (old.deferred_frame === null || typeof old.deferred_frame === 'string') &&
        (old.deferred_fingerprint === null || /^[a-f0-9]{64}$/.test(old.deferred_fingerprint)), 'invalid checkpoint state');
      check(old.must_plan === (old.deferred_frame !== null && old.deferred_fingerprint !== null), 'inconsistent checkpoint deferral');
      this.state = old;
    } else {
      this.state = {schema_version: 1, policy_hash: this.hash, mode, benchmark,
        deferred_frame: null, deferred_fingerprint: null, must_plan: false, last_log_signature: null};
      controller.state.harnessEvolution = this.state;
    }
  }

  planned() {
    this.state.deferred_frame = null; this.state.deferred_fingerprint = null;
    this.state.must_plan = false; this.state.last_log_signature = null;
  }

  apply(controller, baseline) {
    const s = controller.state;
    const assessment = evaluateEligibility(controller, baseline, this.benchmark, this.policy);
    // Capture before mutating deferral counters; RPC owns immutable on-disk inputs.
    controller.evolutionCapture?.({state:controller.snapshot(),baseline_schedule:{...baseline}});
    // Repeated schedule calls may reuse only the same complete decision input.
    const fingerprint = hash({frame: s.current, step: s.step, baseline, pending: controller.planner.state.pending,
      route: controller.planner.active(), obligations: s.obligations, feedback: s.feedback.at(-1),
      evidence: s.evidence[s.recent.at(-1)], transition: s.transitions.at(-1),
      verification: controller.verification.state, lastPlan: s.lastPlan,
      requestedEvidence: s.requestedEvidence, controls: controller.controls?.snapshot() ?? null,
      routeExecution: controller.routeExecution?.snapshot() ?? null});
    let defer = assessment.eligible;
    let reason = assessment.reason;
    if (defer && this.state.must_plan &&
      (this.state.deferred_frame !== s.current || this.state.deferred_fingerprint !== fingerprint)) {
      defer = false; reason = 'deferral_consumed_until_planner_applies';
    }
    if (defer && !this.state.must_plan) {
      this.state.must_plan = true; this.state.deferred_frame = s.current;
      this.state.deferred_fingerprint = fingerprint;
    }
    const result = {...baseline};
    if (defer && this.mode === 'enforce') result.plan = false;
    const decision = {policy_hash: this.hash, mode: this.mode, benchmark: this.benchmark,
      frame_id: s.current, ...assessment, reason, would_defer: defer, changed: baseline.plan !== result.plan,
      baseline_schedule: {...baseline}, effective_schedule: {...result}};
    const signature = hash(decision);
    if (this.state.last_log_signature !== signature) {
      controller.event('evolution_schedule_decision', decision);
      this.state.last_log_signature = signature;
    }
    return result;
  }
}
