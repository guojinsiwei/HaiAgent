// Only categorical decisions can cross the training boundary. The artifact
// cannot carry prompts, task identifiers, examples, code or budget overrides.
import {readFileSync, realpathSync} from 'node:fs';
import path from 'node:path';
import {digest} from './policy.mjs';
import {makeWorkflow, schedules, workflowTriggers} from './workflow.mjs';
import {packWindow, summarizeWindow} from './window-signals.mjs';

export const space = Object.freeze({
  initial: ['propose','branch'],
  alternatives: ['revisit','branch'],
  single: ['branch'],
  blocked: ['branch','propose','compare'],
  repeated: ['advance']
});
for (const actions of Object.values(space)) Object.freeze(actions);

export function parsePolicy(value) {
  if (value?.version !== 1 || Object.keys(value).sort().join() !== 'rules,version' ||
      !value.rules || Object.getPrototypeOf(value.rules) !== Object.prototype)
    throw Error('Invalid exploration policy');
  const rules = {};
  for (const [state, action] of Object.entries(value.rules)) {
    if (!Object.hasOwn(space,state) || !space[state].includes(action))
      throw Error('Unknown exploration state or action');
    rules[state]=action;
  }
  return Object.freeze({version:1,rules:Object.freeze(rules)});
}

export const seed = parsePolicy({version:1,rules:{}});
export function loadPolicy(file,root) {
  if (file === undefined) return seed;
  if (typeof file !== 'string' || !path.isAbsolute(file)) throw Error('Expected an absolute evoPolicy path');
  const target = realpathSync(file), rel = path.relative(root,target);
  if (rel !== '..' && !rel.startsWith('..'+path.sep) && !path.isAbsolute(rel))
    throw Error('Pin evoPolicy outside the workspace');
  return parsePolicy(JSON.parse(readFileSync(target,'utf8')));
}

// Keep the original v2 signals, cooldown, progress deferral and forced
// reviews. Only a quiet, complete prefix can add an earlier review.
export function repeatedPrefix(x) {
  if (x.length<4 || x.some(([valid,edit,,,,,passed,known,interrupted])=>
    !valid || edit || passed || !known || interrupted)) return false;
  const {windowReads,windowFailures}=summarizeWindow(x);
  return windowReads>=2 || windowFailures>=2;
}

export function earlierReview({decision,rows,unresolvedAction,actionsSinceReview,window}) {
  if (decision.action!=='continue' || decision.reason!=='native_window' ||
      decision.recentImprovement || decision.routeCondition || unresolvedAction ||
      actionsSinceReview>=window || actionsSinceReview!==rows.length ||
      rows.some(r=>r.displayPartial || r.jobStage)) return false;
  return repeatedPrefix(packWindow(rows));
}

export function classify({kind, alternatives, protectedProgress, advanced}) {
  if (protectedProgress) return null;
  if (advanced && kind==='route_window') return 'repeated';
  if (kind==='initial') return 'initial';
  if (kind==='route_window') return alternatives ? 'alternatives' : 'single';
  if (workflowTriggers.includes(kind)) return 'blocked';
  return null;
}

const guidance = {
  branch: 'Propose two genuinely distinct, plausible mechanisms when possible. Evaluate both against the public goal and observations. Favor a cheap test that distinguishes them. Do not invent a second route if unsupported.',
  revisit: 'Reassess the active route and the strongest viable ready alternative using current observations. Include both in existing_evaluations when supported. Compare what each would resolve before deciding whether to switch.'
};

export function planStep(planner,context,snapshot,plannerPrompt) {
  const s=planner.state, trigger=context.trigger, {kind}=trigger;
  const ready=s.routes.filter(r=>r.status==='ready' && r.evaluation?.disposition==='retain').map(r=>r.id);
  const state=classify({kind, alternatives:ready.length, advanced:s.timing?.advanced,
    protectedProgress:trigger.delta2Followup || s.protocolFailures>0 || (kind==='route_window' &&
      (s.timing?.protectedProgress || Object.values(s.bindings).some(b=>b.route===s.active && b.revision===s.revision)))});
  const policy=planner.config.explorationPolicy ?? seed;
  const action=policy.rules[state] ?? 'native';
  const level=action==='compare'?2:action==='propose'?1:0;
  const decision={decisionId:digest([digest(policy),s.revision,s.calls,kind,state]),
    state,action,trigger:kind,revision:s.revision,ready};
  return {decision, snapshot:level ? makeWorkflow({version:1,branches:{[kind]:schedules[level]}}) : snapshot,
    plannerPrompt:guidance[action]?plannerPrompt+'\n'+guidance[action]:plannerPrompt};
}

// A requested intervention is not necessarily used. Check the actual v3
// evaluation and follow the selected revision into its first native action.
export function adoption(decision,row,executed) {
  const current=new Set(row.evaluations.filter(e=>e.assessment_source==='current_model').map(e=>e.route_id));
  const reassessed=decision.ready.filter(id=>current.has(id));
  const {action}=decision;
  const adopted=action==='advance' || (action==='branch' && row.proposed_ids.length===2) ||
    (action==='revisit' && current.has(row.from) && reassessed.length>0) ||
    (action==='propose' && executed===2) || (action==='compare' && executed===3);
  return {...decision,adopted,revision:row.revision,selected:row.to,
    switched:!!row.from && row.from!==row.to,selectedAlternative:reassessed.includes(row.to),
    proposed:row.proposed_ids.length,reassessed:reassessed.length};
}
