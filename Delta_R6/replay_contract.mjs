// Replay the stored role payload and answer only. No solver, tools or model calls.
import {createReadStream, existsSync} from 'node:fs';
import {createInterface} from 'node:readline';
import {r6AcceptPlan} from './plan_contract.mjs';

const root = existsSync(new URL('./frozen_delta/semantic-planner.mjs', import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {SemanticPlanner} = await import(root + 'semantic-planner.mjs');
const {parseRoleOutput} = await import(root + 'roles.mjs');
process.env.HLD_PLANNER_PROTOCOL = '3';

function replay(payload, output, revision) {
  const answer = parseRoleOutput(output);
  const planner = () => {
    const p = new SemanticPlanner({semanticPlannerEnabled:true, explorationEnabled:true,
      semanticRouteWindow:12, semanticMaxRoutes:payload.route_window_capacity});
    Object.assign(p.state, structuredClone({routes:payload.routes, active:payload.active_route_id,
      pending:payload.trigger, revision, phase:'solving', taskModel:payload.task_model,
      nextRouteId:Number(payload.next_route_id.slice(1)), archive:payload.recent_evictions}));
    return p;
  };
  const supplied = {...payload.evidence,...payload.control_events};
  const known = Object.fromEntries(payload.known_evidence_ids.map(id=>[id,true]));
  let original = 'accepted';
  try { planner().accept(answer,{...known,...supplied},0); }
  catch (error) { original=error.message; }
  const result = {original, from:payload.active_route_id};
  const candidate = planner();
  try {
    r6AcceptPlan(candidate,answer,supplied,0,(_name,row) => Object.assign(result,row));
    result.historical = candidate.state.history.at(-1).evaluations
      .filter(e => e.assessment_source==='carried_history').map(e=>e.route_id);
    result.current_evaluation = candidate.active().evaluation.assessment_source === 'current_model';
  } catch (error) {
    result.status='rejected';
    result.error=error.message;
    process.exitCode=1;
  }
  console.log(JSON.stringify(result));
}

let count=0;
for (const name of process.argv.slice(2)) {
  const requests = new Map();
  let revision=0;
  for await (const line of createInterface({input:createReadStream(name),crlfDelay:Infinity})) {
    if(!/role_request|role_response|r6_review_requested/u.test(line))continue;
    const r=JSON.parse(line);
    if(r.event==='r6_review_requested')revision=r.revision;
    if(r.role!=='semantic_planner')continue;
    if(r.event==='role_request' && r.payload?.trigger?.r6_anchor)
      requests.set(r.sessionId,{payload:r.payload,revision});
    if(r.event==='role_response' && requests.has(r.sessionId)) {
      const request = requests.get(r.sessionId);
      requests.delete(r.sessionId);
      replay(request.payload,r.output,request.revision);
      count++;
    }
  }
  if(requests.size)throw Error('incomplete R6 semantic review');
}
if(!count)throw Error('no complete R6 review found in audit/kz/*.jsonl');
