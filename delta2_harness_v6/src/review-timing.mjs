import {commandIdentity, digest} from './policy.mjs';
import {routeConditionSignal, substantive} from './route-conditions.mjs';
import {inspectionCycle, repeatedPages} from './route-inspection-cycle.mjs';
import {parsePolicy} from './evolved-policy.mjs';

export const fixedReviewPolicy = Object.freeze({version: 1, stallThreshold: 3});
export const routeReviewPolicy = Object.freeze({version: 2, stallThreshold: 3});

export function parseReviewPolicy(value) {
  if (value?.version === 6) return parsePolicy(value);
  if (value?.version === 5) {
    if (Object.keys(value).sort().join(',') !== 'historyRepeats,stallThreshold,version' ||
        value.stallThreshold !== 3 || ![3,5].includes(value.historyRepeats))
      throw new Error('Expected version 5, stallThreshold 3 and historyRepeats 3 or 5');
    return Object.freeze({version:5,stallThreshold:3,historyRepeats:value.historyRepeats});
  }
  if (value?.version === 4) {
    const {readRepeats, failedChecks} = value;
    if (Object.keys(value).sort().join(',') !== 'failedChecks,readRepeats,stallThreshold,version' ||
        value.stallThreshold !== 3 ||
        !(([2,3].includes(readRepeats) && failedChecks === 0) || (readRepeats === 0 && failedChecks === 2)))
      throw new Error('A v4 policy must change exactly one review decision family');
    return Object.freeze({version:4, stallThreshold:3, readRepeats, failedChecks});
  }
  if (value?.version === 3) {
    if (Object.keys(value).sort().join(',') !== 'blockedReviewAfter,stallThreshold,version' ||
        value.stallThreshold !== 3 || ![4, 8].includes(value.blockedReviewAfter))
      throw new Error('Expected version 3, stallThreshold 3 and blockedReviewAfter 4 or 8');
    return Object.freeze({version:3, stallThreshold:3, blockedReviewAfter:value.blockedReviewAfter});
  }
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

// Only the latest completed operation can request this ordinary review.
// A nonzero search or an expected predicate result is not a failed build,
// failing program or declared check. A pipeline's last status alone cannot
// attribute a diagnostic to a particular command in its output.
function blockedOperation(row) {
  if (row?.tool !== 'bash' || !row.id || !row.key || row.executed !== true || row.complete !== true ||
      row.nativeToolError || row.timedOut || row.aborted || row.displayPartial || row.noMatch ||
      (row.jobStage && row.jobStage !== 'final') || !Number.isInteger(row.exitCode) || row.exitCode <= 0)
    return false;
  if (missingExecutable(row)) return true;
  if (row.pipelineNonzero || row.shellStageCoverage === 'unknown_composite_statuses') return false;
  const failedCheck = row.reviewChecks?.some(check => check.passed === false);
  return Boolean(failedCheck || ['test','build','install'].includes(row.category) ||
    row.reportedDiagnostic || (row.suspect && /Traceback \(most recent call last\):/u.test(row.stderr ?? '')));
}

// The intervention needs two executions of the same check. A shell status,
// a setup error or equal failure counts with different cases are insufficient.
function failedCheckIdentity(row) {
  if (row?.tool !== 'bash' || !row.key || row.exitCode !== 1 || row.noMatch || row.jobStage ||
      row.pipelineNonzero || row.shellStageCoverage === 'unknown_composite_statuses' ||
      row.before !== row.after || typeof row.before!=='string' || !row.before.startsWith('sha256:')) return null;
  const [kind,exe,args] = commandIdentity(row.command ?? '');
  if (kind !== 'literal') return null;
  const summary = testSummary(row);
  if (summary?.failed) {
    const flags = /^(?:\S*\/)?(?:pytest|py\.test)$/u.test(exe) ? args :
      /^python[\d.]*$/u.test(exe) && args[0]==='-m' && args[1]==='pytest' ? args.slice(2) : null;
    if (!flags || flags.some(a => a.startsWith('-') && !['-q','-v','--quiet','--verbose'].includes(a))) return null;
    const cases = [...String(row.stdout).matchAll(/^FAILED[ \t]+(\S+::\S+)(?=[ \t]|$)/gmu)].map(m=>m[1]);
    if (cases.length !== summary.failed || new Set(cases).size !== cases.length) return null;
    return digest([row.key,summary.total,cases.sort()]);
  }
  if (!row.reviewChecks?.some(c=>c.scope && c.passed===false) || !substantive(row)) return null;
  return digest([row.key,row.reviewChecks,row.stdout,row.stderr]);
}

function independentReview(p, rows) {
  const ids = new Set(), calls = new Set();
  for (const row of rows) {
    if (!row?.id || ids.has(row.id) || (row.callId && calls.has(row.callId)) ||
        row.executed !== true || row.complete !== true || row.nativeToolError ||
        row.timedOut || row.aborted || row.displayPartial || row.jobStage) return null;
    ids.add(row.id);
    calls.add(row.callId);
  }
  if (p.readRepeats) {
    const cycle = repeatedPages(rows,p.readRepeats);
    if (!cycle) return null;
    const tail=rows.slice(-p.readRepeats);
    if (new Set(tail.map(r=>r.key)).size<2) return null;
    return {action:'review', reason:'repeated_route_reads', evidenceIds:cycle.evidenceIds};
  }
  const last = rows.at(-1), identity = failedCheckIdentity(last);
  if (!identity) return null;
  let i = rows.length - 2;
  while (i >= 0 && isInspection(rows[i],last.before) && !rows[i].reviewChecks?.length) i--;
  const prior = rows[i];
  if (prior?.after !== last.before || failedCheckIdentity(prior) !== identity) return null;
  return {action:'review', reason:'repeated_failed_check', evidenceIds:[prior.id,last.id]};
}

// rows contains only observations owned by this execution of the current
// route, collected after its most recent review. No later outcome is needed.
export function reviewTimingDecision({policy, route, routeAssessment, rows, actionsSinceReview, window, unresolvedAction = false}) {
  const signals = reviewSignals(rows, unresolvedAction);
  const nativeAction = actionsSinceReview >= window ? 'review' : 'continue';
  const condition = policy?.version >= 2 && !unresolvedAction
    ? routeConditionSignal(route, rows, isInspection, policy.version === 2 ? routeAssessment : null) : null;
  const decide = p => {
    if (!p) return {action: nativeAction, reason: 'native_window'};
    const activeCondition = p.version >= 2 && condition && condition.stepsAfter < p.stallThreshold;
    if (activeCondition && condition.field === 'abandon_when')
      return {action: 'review', reason: 'route_condition_refuted', evidenceIds: condition.evidenceIds};
    if (signals.stallCount >= p.stallThreshold) return {action: 'review', reason: 'repeated_failure'};
    if (signals.inspectionIds.length > p.stallThreshold)
      return {action:'review', reason:'unresolved_diagnostic', evidenceIds:signals.inspectionIds};
    if (actionsSinceReview >= 2 * window) return {action: 'review', reason: 'maximum_window'};
    if (activeCondition && condition.field === 'progress_signal' && nativeAction === 'review')
      return {action: 'continue', reason: 'route_condition_progress', evidenceIds: condition.evidenceIds};
    if (p.version >= 2 && !unresolvedAction && nativeAction === 'continue' && !activeCondition) {
      const cycle = inspectionCycle(route, rows, p.stallThreshold);
      if (cycle) return {action:'review', reason:'route_measurement_pending', evidenceIds:cycle.evidenceIds};
      if (p.version === 4 && !signals.recentImprovement && rows.length === actionsSinceReview) {
        const extra = independentReview(p,rows);
        if (extra) return extra;
      }
      const latest = rows.at(-1);
      if (p.version === 3 && actionsSinceReview >= p.blockedReviewAfter && !signals.recentImprovement) {
        if (blockedOperation(latest))
          return {action:'review', reason:'blocked_operation', evidenceIds:[latest.id]};
        // A route may express its next milestone in arbitrary language. An
        // entire interval of native reads whose tail repeats distinct pages
        // offers an independent reason to ask the planner about the route.
        const repeated = rows.length === actionsSinceReview && repeatedPages(rows,p.stallThreshold,true);
        if (repeated) return {action:'review', reason:'repeated_route_reads', evidenceIds:repeated.evidenceIds};
      }
    }
    if (signals.recentImprovement && nativeAction === 'review')
      return {action: 'continue', reason: signals.publicCheckPassed ? 'public_check_recovered' : 'fewer_failed_checks'};
    return {action: nativeAction, reason: 'native_window'};
  };
  const result = decide(policy);
  const partialInspectionIds = result.reason === 'unresolved_diagnostic'
    ? rows.filter(r => r?.displayPartial && signals.inspectionIds.includes(r.id)).map(r => r.id) : [];
  const fixed = policy?.version >= 2 ? routeReviewPolicy : fixedReviewPolicy;
  return {...signals, ...result, partialInspectionIds, fixedAction: decide(fixed).action, nativeAction,
    ...(policy?.version >= 2 && {routeCondition: condition, legacyAction: decide({...policy, version: 1}).action})};
}
