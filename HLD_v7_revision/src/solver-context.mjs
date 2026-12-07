// DSH already delivers native tool output and the original task to the Solver.
// Send changes in controller state, keeping large records in the task journal.
function excerpt(value, limit) {
  const encoded = JSON.stringify(value ?? null);
  return encoded.length <= limit ? (value ?? null) :
    {excerpt: encoded.slice(0, limit), partial: true, retrieve: 'kz_history id=context'};
}

export function solverUpdate(task, policy, generation, previous) {
  // Building the ordinary panel also refreshes the policy's visible memory set.
  const panel = task.panel(policy).result;
  const planner = task.planner.view();
  const route = planner.active_route;
  const goals = task.goals.view();
  const current = {
    route: route && {id:route.id, hypothesis:route.hypothesis, mechanism:route.mechanism,
      target:route.target, steps:route.steps, progress_signal:route.progress_signal, abandon_when:route.abandon_when},
    planning: {phase:planner.phase, last_error:planner.last_error, pending:planner.pending?.reason},
    goals: goals.goals.map(g => ({id:g.id, title:g.title, status:g.status})),
    focus: excerpt(goals.focus, 1000),
    controller: excerpt(panel.subgoal_controller, 1000),
    gaps: task.completion.open().map(g => ({id:g.id, detail:g.detail, next_step:g.next_step})),
    delivery: task.state.delivery, phase: task.state.budgetView?.phase,
    monitor: excerpt(task.state.monitor, 1200), advice: excerpt(task.state.advice, 1200),
    memories: panel.memories?.map(m => ({id:m.id, conclusion:m.conclusion, applicability:m.applicability})),
    notices: task.state.notices.slice(-3), jobs: panel.background_jobs?.items,
    recovery: panel.error_routes?.local, exploration: panel.exploration?.diagnostic,
    memory_review_required: panel.memory_action_contract?.required,
  };
  // A host surface replacement (including compaction) may drop an earlier
  // delta. Re-emit the current view then, as well as on session restore.
  const reset = !previous || previous.generation !== generation;
  const fields = {}, changes = {};
  for (const [key, value] of Object.entries(current)) {
    fields[key] = JSON.stringify(excerpt(value, 2600));
    if (reset || fields[key] !== previous.fields[key]) changes[key] = JSON.parse(fields[key]);
  }
  const evidence = Object.values(task.state.evidence).filter(r =>
    reset || Number(r.id.slice(1)) > previous.lastEvidence).slice(-5);
  if (evidence.length) changes.observations = evidence.map(r => ({
    id:r.id, tool:r.tool, command:r.command?.slice(0,170), exit:r.exitCode, complete:r.complete,
    ...(reset ? {stdout:r.stdout?.slice(0,220),stderr:r.stderr?.slice(0,160)} : {}),
  }));
  return {state:{generation, fields, lastEvidence:task.state.evidenceNext - 1},
    text:Object.keys(changes).length ?
      'HLD controller update. Changed fields replace earlier values. Use kz_history for full records by evidence ID or id=context.\n'+JSON.stringify(changes) : null};
}
