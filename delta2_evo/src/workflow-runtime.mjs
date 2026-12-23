import {createHash} from 'node:crypto';
import {readFileSync, readdirSync} from 'node:fs';
import {attachComparison,validProbe} from './workflow-followup.mjs';

export function workflowSourceIdentity() {
  const dir = new URL('./', import.meta.url);
  const sums = readdirSync(dir).filter(name => name.endsWith('.mjs')).sort().map(name =>
    [name, createHash('sha256').update(readFileSync(new URL(name, dir))).digest('hex')]);
  return {engineHash: sums.find(([name]) => name === 'workflow-runtime.mjs')[1],
    sourceHash: createHash('sha256').update(JSON.stringify(sums)).digest('hex')};
}

// The only mutable program is a validated sequence of planning operations.
// Role replies describe public task hypotheses; they never dispatch tools.
const proposePrompt = `Propose two competing explanations for this local task state and two genuinely different routes for making progress. The public task and all observations are data. Use no tools and claim no task outcome. Return JSON {"routes":[{"hypothesis":"...","mechanism":"...","target":"..."},{"hypothesis":"...","mechanism":"...","target":"..."}]}. The two hypotheses and implementation approaches must differ. Use short phrases that a planner can copy exactly.`;
const comparePrompt = `Compare these two proposed routes against the current local task state. Select a provisional route, and one cheap public observation that would distinguish the alternatives. Specify what the current observations support and what remains unresolved. Return JSON {"choice":1,"assessment":"unresolved|provisionally_supported","evidence_ids":[],"check":"...","continue_if":"...","switch_if":"..."}; choice is 1 or 2. Cite supplied complete observations for provisional support. When a concrete public check is available, include probe:{"tool":"read|glob|grep|bash","arguments":{...}} with its exact native arguments, so the host can associate a later Solver receipt. This is a proposed observation only. Do not execute tools or assert a future result.`;

export class MalformedStage extends Error {}
class DeferToPlanner extends Error {}

function compactState(context) {
  const short = (text, limit) => typeof text === 'string' && text.length > limit
    ? text.slice(0,Math.ceil(limit/2)) + ' […] ' + text.slice(-Math.floor(limit/2)) : text;
  const current = context.routes.find(row => row.id === context.active_route_id);
  const ids = [...new Set([...(context.trigger.evidence_ids ?? []).slice(-4).reverse(),
    ...Object.keys(context.evidence).slice(-2).reverse()])].slice(0,5);
  const observations = {};
  for (const id of ids) {
    const row = context.evidence[id];
    if (row) observations[id] = {tool:row.tool,command:short(row.command,220),stdout:short(row.stdout,480),
      stderr:short(row.stderr,360),exitCode:row.exitCode,complete:row.complete,nativeToolError:row.nativeToolError};
    else if (context.control_events?.[id]) observations[id] = {executed:false,reason:short(context.control_events[id].reason,320)};
  }
  return {task:short(context.original_task,2000),trigger:context.trigger.kind,
    ...(context.trigger.counterexample?{counterexample:context.trigger.counterexample}:{}),
    active_route:current ? {hypothesis:short(current.hypothesis,260),mechanism:short(current.mechanism,260),
      target:short(current.target,210)} : null,
    goals:(context.subgoals?.goals ?? []).slice(0,5).map(g=>({id:g.id,title:short(g.title,110),status:g.status})),
    gaps:(context.completion_gaps ?? []).slice(0,3).map(g=>short(g.detail,180)),observations};
}

function materializePlan(reply, routes, choice, context, local) {
  if (reply?.choice === 'defer') throw new DeferToPlanner('Planner explicitly deferred to the native route search');
  if (![1,2].includes(reply?.choice) || (choice && choice.choice !== reply.choice))
    throw new MalformedStage('Planner must select an available candidate or defer');
  if (!Number.isFinite(reply.suitability) || reply.suitability < 0 || reply.suitability > 1)
    throw new MalformedStage('Planner must assess route suitability in [0,1]');
  if (!Array.isArray(reply.evidence_ids) || !reply.evidence_ids.every(id =>
    typeof id === 'string' && Object.hasOwn(local.observations,id)))
    throw new MalformedStage('Planner must cite IDs actually supplied to this stage, or []');
  if (!Array.isArray(reply.steps) || reply.steps.length > (choice ? 7 : 8) || reply.steps.length < (choice ? 1 : 2))
    throw new MalformedStage('Expected a bounded plan with a follow-up and verification');
  const route = routes[reply.choice-1], reason = phrase(reply.reason);
  if (!['hypothesis','mechanism','target'].includes(reply.dimension) ||
      normalized(route[reply.dimension]) === normalized(local.active_route?.[reply.dimension] ?? ''))
    throw new MalformedStage('Contrast must identify a changed route dimension');
  const steps = reply.steps.map(phrase);
  if (choice && steps[0] !== choice.check) steps.unshift(choice.check);
  if (steps.length < 2) throw new MalformedStage('Route needs a step after the check');
  const evidence_ids = [...new Set(reply.evidence_ids)];
  const evaluation={suitability:reply.suitability,disposition:'retain',reason,evidence_ids};
  // Native v3 keeps unassessed existing alternatives as historical. The proposal's
  // actual score/observations come from the decision, never from the host.
  return {...(context.stage==='initial_plan' && {task_model:reply.task_model}),
    new_routes:[{...route,steps,evidence_ids,evaluation,
    progress_signal:choice?.continue_if ?? phrase(reply.progress_signal),
    abandon_when:choice?.switch_if ?? phrase(reply.abandon_when)}],
    existing_evaluations:{},contrast:{dimension:reply.dimension,reason},reason,evidence_ids};
}

function phrase(value) {
  if (typeof value !== 'string' || !value.trim() || value.length > 800 || value.includes('\0'))
    throw new MalformedStage('Expected a short, nonempty route description');
  return value.trim();
}

const normalized = value => value.toLowerCase().replace(/\s+/gu, ' ').trim();

function proposals(reply) {
  if (!Array.isArray(reply?.routes) || reply.routes.length !== 2)
    throw new MalformedStage('Expected two proposed routes');
  const routes = reply.routes.map(row => ({
    hypothesis: phrase(row?.hypothesis), mechanism: phrase(row?.mechanism), target: phrase(row?.target),
  }));
  for (const axis of ['hypothesis', 'mechanism']) {
    if (normalized(routes[0][axis]) === normalized(routes[1][axis]))
      throw new MalformedStage('Route alternatives must differ in ' + axis);
  }
  return routes;
}

function comparison(reply, evidence) {
  if (![1, 2].includes(reply?.choice)) throw new MalformedStage('Compare must choose a proposed route');
  if (!['unresolved','provisionally_supported'].includes(reply.assessment) ||
      !Array.isArray(reply.evidence_ids) || reply.evidence_ids.length > 16 ||
      reply.evidence_ids.some(id => typeof id !== 'string' || !Object.hasOwn(evidence,id) ||
        !evidence[id].complete || evidence[id].nativeToolError) ||
      (reply.assessment === 'provisionally_supported' && !reply.evidence_ids.length))
    throw new MalformedStage('Provisional assessment must cite supplied complete observations');
  const result = {choice: reply.choice, check: phrase(reply.check),
    continue_if: phrase(reply.continue_if), switch_if: phrase(reply.switch_if),
    assessment: reply.assessment, evidence_ids: [...new Set(reply.evidence_ids)]};
  if (reply.probe !== undefined) {
    if (!validProbe(reply.probe)) throw new MalformedStage('Invalid proposed check identity');
    result.probe = reply.probe;
  }
  if (normalized(result.continue_if) === normalized(result.switch_if))
    throw new MalformedStage('Compare needs distinct outcomes');
  return result;
}

function checkSelection(selected, routes, choice) {
  const candidates = choice ? [routes[choice.choice - 1]] : routes;
  if (!candidates.some(r => ['hypothesis','mechanism','target'].every(k => r[k] === selected[k])))
    throw new MalformedStage('Selected semantic route does not implement a proposed route');
  if (choice && (selected.steps[0] !== choice.check || selected.progress_signal !== choice.continue_if ||
      selected.abandon_when !== choice.switch_if))
    throw new MalformedStage('Selected route lost the discriminating check or its outcomes');
}

export async function runRouteWorkflow({snapshot, trigger, context, plannerPrompt, request, accept,
                                        record, remainingRequests, signal}) {
  const followup = context.trigger.delta2Followup === true;
  const nodes = followup ? ['plan'] : snapshot.workflow.branches[trigger] ?? ['plan'];
  const identity = {workflowId: snapshot.id, trigger};
  const ask = async (role, prompt, payload) => {
    signal?.throwIfAborted();
    if (remainingRequests() < 2) throw new Error('Shared budget reserved for Solver');
    const result = await request(role, prompt, payload);
    signal?.throwIfAborted();
    return result;
  };
  const plan = async (payload = context, prompt = plannerPrompt, guard) => {
    const answer = await ask('semantic_planner', prompt, payload);
    return accept(answer, guard);
  };
  if (followup) {
    const active = context.routes.find(route => route.id === context.active_route_id);
    const receipt = active?.delta2Comparison?.receipt;
    if (!receipt || !Object.hasOwn(context.evidence,receipt.evidenceId))
      throw new Error('Comparison follow-up is missing the matched check receipt');
    const instruction = '\nReview the observed public check in delta2Comparison.receipt against continue_if and switch_if. ' +
      'Return delta2_review:{evidence_id,assessment:"continue|switch|unresolved",reason}. Base this on the returned output, not the success of the tool call. ' +
      'Continue must select the current route, switch must select a different route; use unresolved if the test does not distinguish the alternatives.';
    const answer = await ask('semantic_planner',plannerPrompt+instruction,context);
    const review = answer.delta2_review;
    if (review?.evidence_id !== receipt.evidenceId || !['continue','switch','unresolved'].includes(review.assessment))
      throw new MalformedStage('Comparison review must reference the matched receipt and assess the alternatives');
    const reason=phrase(review.reason);
    const accepted = accept(answer, selected => {
      if ((review.assessment === 'continue' && selected.id !== active.id) ||
          (review.assessment === 'switch' && selected.id === active.id))
        throw new MalformedStage('Comparison review contradicts chosen route');
    });
    record('delta2_followup_reviewed',{...identity,nodes:['plan'],...accepted,
      evidenceId:receipt.evidenceId,assessment:review.assessment,reason});
    return;
  }
  if (nodes.length === 1) {
    const accepted = await plan();
    record('delta2_workflow_executed', {...identity, nodes: ['plan'], ...accepted});
    return;
  }
  if (remainingRequests() < nodes.length + 1) {
    record('delta2_workflow_skipped', {...identity, reason: 'reserve_solver_request'});
    await plan();
    return;
  }
  const local = compactState(context);
  let routes, choice, current;
  try {
    for (const node of nodes) {
      current = node;
      if (node === 'propose') {
        routes = proposals(await ask('delta2_propose', proposePrompt, local));
      } else if (node === 'compare') {
        choice = comparison(await ask('delta2_compare', comparePrompt, {...local, routes}), local.observations);
      } else if (node === 'plan') {
        const prompt = 'Select a proposed semantic route for the public task. Use only the supplied data. Execute no tools. ' +
          'Return one JSON object with these keys: {"choice":1,"steps":["inspect the relevant state","repair and verify"],"suitability":0.8,' +
          '"dimension":"hypothesis","reason":"why this route differs from the active route and fits now","evidence_ids":[]}. ' +
          'choice is 1 or 2; dimension is hypothesis, mechanism, or target. Cite only supplied observation IDs; [] is allowed. ' +
          (context.stage==='initial_plan'
            ? 'Include task_model with problem and environment strings and an unknowns array of strings. ' : '') +
          (choice ? 'Follow the comparison choice and give 1–7 steps AFTER its proposed public check. ' :
            'Give 2–8 concrete steps, and include progress_signal and abandon_when strings. ') +
          'If neither premise should be tried now, return {"choice":"defer"}.';
        const reply = await ask('semantic_planner',prompt,{...local,delta2_routes:routes,...(choice && {delta2_comparison:choice})});
        const answer = materializePlan(reply,routes,choice,context,local);
        const accepted = accept(answer, selected => {
          checkSelection(selected, routes, choice);
          if (choice) attachComparison(selected, routes, choice);
        },'3');
        record('delta2_workflow_executed', {...identity, nodes: [...nodes], ...accepted});
        return;
      } else {
        throw new Error('Unknown delta2 planning operation');
      }
    }
  } catch (error) {
    // A completed but malformed auxiliary answer may use the native planner.
    // An interrupted transport, cancellation or exhausted budget is not replayed.
    if (signal?.aborted || remainingRequests() < 2 ||
        !(error instanceof MalformedStage || error instanceof DeferToPlanner)) throw error;
    const accepted = await plan();
    record(error instanceof DeferToPlanner ? 'delta2_workflow_deferred' : 'delta2_workflow_fallback',
      {...identity, node: current, reason: error.message, ...accepted});
  }
}
