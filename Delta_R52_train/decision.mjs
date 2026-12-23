// Dispatch one bounded experiment after the first accepted semantic plan.
// The learned table contains only class names. It cannot change any budgets or gates.
export function firstDecision(entry, policy) {
  const p=entry.full.planner, s=p.state, current=p.active();
  if(!policy || !current || s.revision!==1 || s.trainingDecision || current.executions ||
      s.pending || s.phase!=='solving' || p.pendingActions(entry.full.jobs.active().length>0))return;
  const rivals=s.routes.filter(r=>r.id!==s.active && r.status==='ready');
  const state=rivals.length?'rival':'solo';
  const action=policy[state];
  const instructions={
    native:'',
    deepen:'Follow the active route. Identify the first unresolved prediction of its mechanism and test it with a cheap, task-relevant observation. If already supported, implement the smallest justified step. Reassess on contradiction.',
    contrast:rivals.length
      ? 'Before committing to a route, compare the active premise with '+rivals[0].id+'. Prefer a cheap public observation with different predicted outcomes. Use it to decide whether to deepen the active route or seek replanning.'
      : 'Name the strongest plausible alternative to the active premise. Prefer one cheap public observation that can distinguish the premises before committing. Reassess if it refutes the current plan.'
  };
  if(!Object.hasOwn(instructions,action))throw Error('invalid learned choice');
  s.trainingDecision={state,route:s.active,rivals:rivals.map(r=>r.id),revision:s.revision,action};
  return {detail:s.trainingDecision,text:instructions[action]};
}
