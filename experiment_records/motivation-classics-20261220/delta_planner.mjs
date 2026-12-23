// Diagnostic adapter. A decision checkpoint is externally scheduled; no fake shell history.
import {readFileSync} from 'node:fs';
import {SemanticPlanner, SEMANTIC_V3} from './frozen/semantic-planner.mjs';
import {CONTRACT_GUIDANCE, requirementCatalog} from './frozen/public-contract.mjs';
import {parseRoleOutput} from './frozen/roles.mjs';
process.env.HLD_PLANNER_PROTOCOL='3';
const {task,items,text}=JSON.parse(readFileSync(0,'utf8'));
const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticReconnaissanceSteps:3,semanticRouteWindow:12,semanticPlannerCooldown:4,semanticMaxRoutes:12});
planner.queue('initial',[]);
if(!planner.due(0))throw Error('planner not ready');
planner.started(0);
const memories=items.map((content,i)=>({id:'M'+(i+1),content,source:'external prior ticket',status:'unverified for this issue'}));
const payload={stage:'initial_plan',original_task:task,trigger:planner.state.pending,task_model:null,routes:[],active_route_id:null,route_window_capacity:12,previous_error:null,known_evidence_ids:[],next_route_id:'D1',recent_evictions:[],evidence:{},control_events:{},requirement_catalog:requirementCatalog(task),completion_gaps:[],subgoals:[],memories,advice:null};
if(!text)console.log(JSON.stringify({system:SEMANTIC_V3+'\n'+CONTRACT_GUIDANCE,payload}));
else {
 try {
  const answer=parseRoleOutput(text);
  planner.accept(answer,{},0);
  planner.active().memory_use=(Array.isArray(answer.memory_use)?answer.memory_use:[]).slice(0,4).filter(m=>memories.some(x=>x.id===m?.id)&&['apply','recheck','reject'].includes(m?.decision)&&m?.reason?.trim());
  console.log(JSON.stringify({ok:true,view:planner.view(),events:planner.drain()}));
 }catch(e){console.log(JSON.stringify({ok:false,error:e.message.slice(0,240)}))}
}
