import {commandIdentity, digest} from './policy.mjs';
import {routeConditionSignal} from './route-conditions.mjs';
import {inspectionCycle} from './route-inspection-cycle.mjs';

export const fixedReviewPolicy = Object.freeze({version: 1, stallThreshold: 3});
export const routeReviewPolicy = Object.freeze({version: 2, stallThreshold: 3});

export function parseReviewPolicy(value) {
  if (!value || Object.keys(value).sort().join(',') !== 'stallThreshold,version' ||
      ![1, 2].includes(value.version) || !Number.isSafeInteger(value.stallThreshold) ||
      value.stallThreshold < 2 || value.stallThreshold > 8)
    throw new Error('Expected a version-1 or version-2 review policy with stallThreshold between 2 and 8');
  return Object.freeze({version: value.version, stallThreshold: value.stallThreshold});
}

export const reviewPolicyId = policy => policy == null ? 'native' : digest(parseReviewPolicy(policy));

// Compare a complete pytest invocation of the same scope. Collection errors,
// skips, interrupted suites and compound shell statuses do not establish progress.
function testSummary(row) {
  if (row.category !== 'test' || !/^(?:\S*\/)?(?:pytest|py\.test)\b|^python[\d.]*\s+-m\s+pytest\b/u.test(row.command ?? ''))
    return null;
  const lines = String(row.stdout || row.stderr || '').trim().split('\n');
  const summary = lines.at(-1).trim().match(/^=*\s*(\d+ (?:failed|passed)(?:, \d+ (?:failed|passed))*) in \d+(?:\.\d+)?s\s*=*$/u);
  if (!summary || lines.slice(0,-1).some(line => / in \d+(?:\.\d+)?s\s*=*\s*$/u.test(line))) return null;
  const counts = Object.fromEntries([...summary[1].matchAll(/(\d+) (failed|passed)/gu)].map(m => [m[2], Number(m[1])]));
  const failed = counts.failed ?? 0;
  if (failed ? row.exitCode !== 1 : row.exitCode !== 0) return null;
  const total = failed + (counts.passed ?? 0);
  return total > 0 && Number.isSafeInteger(total) ? {failed, total} : null;
}

function missingExecutable(row) {
  if (row.exitCode !== 127) return null;
  // The shell itself could not start the attempted command. Count this
  // explicit, public setup dependency even for a script with multiple stages.
  for (const line of String(row.stderr ?? '').split('\n')) {
    const m = line.trim().match(/^(?:(?:\/\S*\/)?(?:ba|da|z)?sh:\s*(?:line \d+:\s*|\d+:\s*)?)?([\w./+-]+): (?:command not found|not found|No such file or directory)$/u);
    if (m && (row.command ?? '').split(/(?:^|&&|;|\n)/u)
      .some(stage => stage.trimStart().split(/\s+/u)[0] === m[1])) return m[1];
  }
  return null;
}

function observation(row, index) {
  if (!row?.id || !row.key || row.tool !== 'bash') return null;
  const publicChecks = row.reviewChecks ?? [];
  const missing = missingExecutable(row);
  const checkLike = row.category === 'build' || row.category === 'test' || row.runtimeProbe || row.reportedDiagnostic || publicChecks.length || missing;
  const unknown = checkLike ? {id: row.id, key: row.key, index, publicChecks: []} : null;
  if (!row.complete || !row.executed || row.nativeToolError || row.jobStage && row.jobStage !== 'final' ||
      (row.shellStageCoverage === 'unknown_composite_statuses' || row.pipelineNonzero) && !missing) return unknown;
  const summary = testSummary(row);
  const diagnostic = missing || row.reportedDiagnostic || String(row.stderr ?? '').split('\n')
    .map(line => line.trim()).find(line => /^(?:[\w.]+(?:Error|Exception):\s+|(?:fatal )?error:\s+)/iu.test(line));
  const actualRuntime = /^\s*(?:python[\d.]*|node|ruby|perl|\.\/[^\s]+)(?:\s|$)/u.test(row.command ?? '');
  if (!summary && !checkLike && !(actualRuntime && diagnostic)) return null;
  let failure = null;
  if (Number.isInteger(row.exitCode) && row.exitCode !== 0) {
    if (summary?.failed) {
      const ids = [...String(row.stdout).matchAll(/^FAILED\s+(\S+::\S+)/gmu)].map(m => m[1]).sort();
      if (ids.length === summary.failed) failure = digest([summary.total, ids]);
    }
    if (!failure && diagnostic) failure = digest([row.exitCode, diagnostic]);
    if (!failure && (row.rawHashes?.stdout || row.rawHashes?.stderr) && (row.stdout || row.stderr))
      failure = digest([row.exitCode, row.rawHashes.stdout, row.rawHashes.stderr]);
  }
  const diagnosticAnchor = Boolean(failure && (summary?.failed || diagnostic || row.category === 'build' || row.category === 'test'));
  return {id: row.id, key: row.key, index, summary, failure, publicChecks, diagnosticAnchor};
}

// A diagnostic followed by inspection work is a reason to reconsider the
// route, even though the failure has not been rechecked. A write or an
// opaque action closes this specific observation window immediately.
function isInspection(row, scope) {
  if (!row?.executed || row.nativeToolError || row.jobStage || !scope?.startsWith('sha256:') ||
      row.before !== scope || row.after !== scope) return false;
  if (['read','glob','grep'].includes(row.tool))
    return row.complete === true || (row.executionStatus === 'native_tool_returned' && row.displayPartial === true);
  if (row.tool !== 'bash' || !row.complete || row.exitCode !== 0) return false;
  const command = (row.command ?? '').trim().replace(/^cd\s+[\w./-]+\s*&&\s*/u, '');
  if (/[;&<>\n\r]/u.test(command)) return false;
  return command.split('|').every(stage => {
    const [kind, exe, args] = commandIdentity(stage.trim());
    if (kind !== 'literal' || !['cat','head','tail','ls','stat','file','rg','grep','wc','pwd'].includes(exe)) return false;
    return !args.some(arg => /^(?:--(?:pre|follow|files-from)(?:=|$)|-[^\s]*[fF]$)/u.test(arg));
  });
}

function reviewSignals(rows, unresolvedAction) {
  const checks = rows.map(observation).filter(Boolean);
  const current = checks.at(-1);
  const evidenceIds = [];
  const following = current ? rows.slice(current.index + 1) : [];
  const stillCurrent = !unresolvedAction && following.every(row => isInspection(row, rows[current.index].after));
  const inspections = current?.diagnosticAnchor && following.length && stillCurrent ?
    [...new Set(following.map(r => r.id))] : [];
  const inspectionIds = inspections.length ? [current.id, ...inspections] : [];
  if (!current || !stillCurrent || rows.length - current.index > 3)
    return {recentImprovement: false, publicCheckPassed: false, stallCount: 0, evidenceIds, inspectionIds};
  const previous = checks.at(-2);
  const comparable = previous?.key === current.key &&
    current.summary && previous.summary && previous.summary.total === current.summary.total;
  const publicCheckPassed = Boolean(previous?.key === current.key && current.publicChecks.some(check =>
    check.passed === true && previous.publicChecks.some(prior => prior.scope === check.scope && prior.passed === false)));
  const recentImprovement = publicCheckPassed || Boolean(comparable && current.summary.failed < previous.summary.failed);
  if (recentImprovement) return {recentImprovement, publicCheckPassed, stallCount: 0, evidenceIds: [previous.id, current.id],inspectionIds:[]};
  if (current.failure) {
    for (let i = checks.length - 1; i >= 0; i--) {
      const check = checks[i];
      if (check.key !== current.key || check.failure !== current.failure) break;
      evidenceIds.unshift(check.id);
    }
  }
  return {recentImprovement, publicCheckPassed, stallCount: evidenceIds.length, evidenceIds, inspectionIds};
}

// rows contains only observations owned by this execution of the current
// route, collected after its most recent review. No later outcome is needed.
export function reviewTimingDecision({policy, route, routeAssessment, rows, actionsSinceReview, window, unresolvedAction = false}) {
  const signals = reviewSignals(rows, unresolvedAction);
  const nativeAction = actionsSinceReview >= window ? 'review' : 'continue';
  const condition = policy?.version === 2 && !unresolvedAction ? routeConditionSignal(route, rows, isInspection, routeAssessment) : null;
  const decide = p => {
    if (!p) return {action: nativeAction, reason: 'native_window'};
    const activeCondition = p.version === 2 && condition && condition.stepsAfter < p.stallThreshold;
    if (activeCondition && condition.field === 'abandon_when')
      return {action: 'review', reason: 'route_condition_refuted', evidenceIds: condition.evidenceIds};
    if (signals.stallCount >= p.stallThreshold) return {action: 'review', reason: 'repeated_failure'};
    if (signals.inspectionIds.length > p.stallThreshold)
      return {action:'review', reason:'unresolved_diagnostic', evidenceIds:signals.inspectionIds};
    if (actionsSinceReview >= 2 * window) return {action: 'review', reason: 'maximum_window'};
    if (activeCondition && condition.field === 'progress_signal' && nativeAction === 'review')
      return {action: 'continue', reason: 'route_condition_progress', evidenceIds: condition.evidenceIds};
    if (p.version === 2 && !unresolvedAction && nativeAction === 'continue' && !activeCondition) {
      const cycle = inspectionCycle(route, rows, p.stallThreshold);
      if (cycle) return {action:'review', reason:'route_measurement_pending', evidenceIds:cycle.evidenceIds};
    }
    if (signals.recentImprovement && nativeAction === 'review')
      return {action: 'continue', reason: signals.publicCheckPassed ? 'public_check_recovered' : 'fewer_failed_checks'};
    return {action: nativeAction, reason: 'native_window'};
  };
  const result = decide(policy);
  const partialInspectionIds = result.reason === 'unresolved_diagnostic'
    ? rows.filter(r => r?.displayPartial && signals.inspectionIds.includes(r.id)).map(r => r.id) : [];
  const fixed = policy?.version === 2 ? routeReviewPolicy : fixedReviewPolicy;
  return {...signals, ...result, partialInspectionIds, fixedAction: decide(fixed).action, nativeAction,
    ...(policy?.version === 2 && {routeCondition: condition, legacyAction: decide({...policy, version: 1}).action})};
}
