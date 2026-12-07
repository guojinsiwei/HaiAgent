import {digest} from './policy.mjs';

// A proposed validation script missing from disk is a checker defect. A missing
// file named in the assignment, or a missing input read by the script, may be
// a real task defect. Never classify either as a broken checker by this rule.
export function checkerUnavailable(receipt, task) {
  if (!receipt.observation_complete || !receipt.execution_identity?.exact_command ||
      ['tool_error','not_executed','unknown'].includes(receipt.command_execution)) return true;
  const match = String(receipt.stderr).match(/can't open file ['"]([^'"]+)['"].*No such file or directory/i);
  if (!match) return false;
  const name = match[1].split('/').pop();
  return !!name && !task.includes(name) && receipt.command.command.includes(name);
}

export function reviewFeedback(receipts, verdict, catalog) {
  const failed = receipts.find(r => r.check_available && !r.passed &&
    r.basis?.level === 'attributed_correctness_basis' &&
    (r.exitCode !== 0 || r.assertions?.some(a => a.status === 'not_met')));
  if (failed) return {kind:'failed_public_check', evidence_id:failed.evidence_id,
    command:failed.command.command, result:(failed.stderr || failed.stdout || '').slice(-750),
    assertions:failed.assertions};
  const claim = verdict.counterexample;
  const row = claim && receipts.find(r => r.evidence_id === claim.evidence_id && r.check_available);
  if (row && catalog.some(r => r.id === claim.requirement_ref) &&
      ['stdout','stderr'].includes(claim.field) && typeof claim.quote === 'string' &&
      claim.quote.trim() && row[claim.field]?.includes(claim.quote) && typeof claim.reason === 'string' && claim.reason.trim())
    return {kind:'observed_discrepancy', evidence_id:row.evidence_id, requirement_ref:claim.requirement_ref,
      observation:claim.quote.slice(0,350), reason:claim.reason.slice(0,500)};
  return null;
}

// Compare requested outputs and observations from the previous review's checks.
// For tasks with no known public targets use the ordinary workspace fingerprint.
export function submissionIdentity(state, commands, world) {
  const requested = new Set(state.delivery?.requested_artifacts ?? []);
  for (const name of Object.keys(state.dependencies ?? {})) {
    if ((name.includes('/') && state.taskGoal?.includes(name)) || state.taskGoal?.includes('/'+name) ||
        state.taskGoal?.includes('`'+name+'`')) requested.add(name);
  }
  const targets = [...requested].sort().map(name => [name,state.dependencies?.[name]]);
  const latest = new Map();
  for (const row of Object.values(state.evidence ?? {})) {
    if (commands.includes(row.command) && row.complete && row.executed && !row.nativeToolError)
      latest.set(row.command,[row.exitCode,row.rawHashes ?? [row.stdout,row.stderr]]);
  }
  const fallback = !targets.length || targets.some(([,v])=>!v || v==='unknown');
  if (fallback && !world && !state.scope?.startsWith('sha256:')) return null;
  return digest([targets, fallback ? state.scope : null, world && [world.revision,world.submitted],
    commands.map(command => latest.get(command) ?? null)]);
}
