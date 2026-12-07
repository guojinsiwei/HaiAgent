import {stable} from './policy.mjs';

// This recognizes successive views of an invocation, never equivalent outputs.
// Keep the producer, input, working directory and options literal. Reading a
// plain file or choosing a nonadjacent target is outside this diagnostic.
function page(args) {
  if (!args || args.run_in_background || typeof args.command !== 'string') return null;
  const {command, description, ...options} = args;
  const match = /^((?:cd [\w./-]+ && )?\/tmp\/[\w./-]+ < [\w./-]+(?: 2>&1)? \| sed -n )'(\d{1,8}),(\d{1,8})p'$/u.exec(command);
  if (!match || Number(match[3]) <= Number(match[2])) return null;
  return {key:stable([match[1],options]), start:Number(match[2]), end:Number(match[3])};
}

export function pagedDiagnosticFollowup(task, call, scope) {
  if (call.name !== 'bash' || !task.planner.enabled || !/^sha256:[a-f0-9]{64}$/u.test(scope)) return null;
  const change = task.planner.state.history?.at(-1);
  const handoff = change?.trigger?.handoff;
  if (!handoff?.next_check || change.source !== 'planner' || change.trigger.kind !== 'monitor_stalled' ||
      !change.from || change.from === change.to || change.to !== task.planner.state.active ||
      (handoff.obligation && handoff.obligation !== task.routeObligation()) ||
      task.state.pagingReminder === change.revision) return null;
  const next = page(call.arguments);
  if (!next) return null;
  const state = task.state;
  const latest = state.evidenceNext - 1;
  if (state.evidence['E'+latest]?.semanticRoute !== change.to) return null;
  const cited = new Set(handoff.evidence_ids);
  if (cited.size < 2) return null;
  let later = next;
  for (let n=latest; n>0; n--) {
    const row = state.evidence['E'+n];
    if (!row?.executed || !row.complete || row.tool !== 'bash' || row.nativeToolError || row.jobStage ||
        row.exitCode !== 0 || row.before !== scope || row.after !== scope || row.goalProofs?.length ||
        row.checkStatus === 'public_check_passed' || /^kz-(?:critic|rollback)-/u.test(row.callId) ||
        (handoff.obligation && row.goalContext !== handoff.obligation)) break;
    const prior = page(row.arguments);
    if (prior?.key !== next.key || later.start <= prior.start || later.start > prior.end+1 || later.end <= prior.end) break;
    later = prior;
    cited.delete(row.id);
    if (latest-n+1 >= 6 && !cited.size) {
      // One reminder per confirmed switch. An intentional reissue is available,
      // even if the changing page contains information the monitor overlooked.
      state.pagingReminder = change.revision;
      return {allowed:false, executed:false, reason:'continued_diagnostic_paging',
        previous_route:change.from, active_route:change.to, evidence_ids:handoff.evidence_ids,
        next_check:handoff.next_check, next_planned_step:task.planner.active()?.steps?.[0],
        instruction:'The pages contain different data, but this continues the same scan after a reported stall and route change. Try the selected check or seek directly to the specific observation that would distinguish the hypotheses. Repeat this call to read the page if needed.'};
    }
  }
  return null;
}
