// Reads archived role answers on stdin. No tool execution or model calls.
import {readFileSync} from 'node:fs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';

process.env.HLD_PLANNER_PROTOCOL='3';
const counts={};
for(const row of JSON.parse(readFileSync(0,'utf8'))) {
  const {batch,task,request,answer,archive,accepted}=row;
  const byTask=counts[batch]??={};
  const result=byTask[task]??={plans:0,previouslyAccepted:0,stillAccepted:0,recovered:0,changedSelection:0};
  result.plans++;
  if(accepted)result.previouslyAccepted++;
  const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,
    semanticMaxRoutes:request.route_window_capacity});
  Object.assign(planner.state,{active:request.active_route_id,pending:request.trigger,
    routes:request.routes,archive,nextRouteId:Number(request.next_route_id.slice(1))});
  const known=Object.fromEntries([...request.known_evidence_ids,...Object.keys(request.control_events)].map(id=>[id,{}]));
  try {
    planner.accept(JSON.parse(answer),known,0);
    if(accepted) {
      result.stillAccepted++;
      if(planner.state.active!==row.selected)result.changedSelection++;
    }else result.recovered++;
  }catch(error) {
    if(accepted)console.error(batch,task,row.selected,error.message);
  }
}
console.log(JSON.stringify(counts,null,2));
