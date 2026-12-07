// Deterministic expansion only. Native graph/source validators still decide admissibility.
import {createHash} from 'node:crypto';
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
export const workflowDigest=x=>createHash('sha256').update(JSON.stringify(stable(x))).digest('hex');
export function workflowExecutionDigest(graph) {
  if (!object(graph) || !Array.isArray(graph.nodes)) return workflowDigest(graph);
  const nodes = [...graph.nodes].sort((a, b) => String(a?.id).localeCompare(String(b?.id)));
  return workflowDigest({...graph, nodes});
}
const check=(ok,message)=>{if(!ok)throw Error('workflow proposal: '+message);};
const exact=(value,keys)=>object(value)&&Object.keys(value).sort().join(',')===[...keys].sort().join(',');
const own=(value,key)=>Object.hasOwn(value,key);

export function normalizeWorkflowProposal(raw,parent,{requireDecision=false}={}) {
  check(object(raw),'response must be an object');
  const result=structuredClone(raw),decision=result.workflow_decision;
  if(requireDecision)check(decision!==undefined,'workflow_decision is required; explicitly choose change or no_change with a reason');
  if(decision!==undefined) {
    check(exact(decision,['action','reason'])&&['change','no_change'].includes(decision.action)&&
      typeof decision.reason==='string'&&decision.reason.trim().length>0&&decision.reason.length<=4000,'invalid workflow_decision');
    const changes=own(result,'workflow')||own(result,'workflow_patch');
    check((decision.action==='change')===changes,'change requires workflow or workflow_patch; no_change must omit both');
    delete result.workflow_decision;
  }
  if(own(result,'workflow_patch')) {
    check(!own(result,'workflow'),'use either workflow or workflow_patch');
    check(object(parent)&&parent.hook==='agent_main'&&Array.isArray(parent.nodes),'patch requires exact agent_main parent');
    const patch=result.workflow_patch,required=['base_sha256','upsert_nodes','remove_node_ids'];
    const optional=['entry','max_steps','max_role_calls','max_solver_calls','max_model_requests'];
    check(object(patch)&&required.every(k=>own(patch,k))&&Object.keys(patch).every(k=>[...required,...optional].includes(k)),'invalid workflow_patch fields');
    check(patch.base_sha256===workflowDigest(parent),'patch parent hash mismatch');
    check(Array.isArray(patch.upsert_nodes)&&Array.isArray(patch.remove_node_ids),'patch node edits must be lists');
    const ids=patch.upsert_nodes.map(node=>node?.id),removed=patch.remove_node_ids;
    check(patch.upsert_nodes.every(node=>object(node)&&typeof node.id==='string')&&
      removed.every(id=>typeof id==='string')&&new Set(ids).size===ids.length&&new Set(removed).size===removed.length,'invalid or duplicate patch node IDs');
    const nodes=new Map(parent.nodes.map(node=>[node.id,structuredClone(node)]));
    check(removed.every(id=>nodes.has(id)&&!ids.includes(id)),'removed node must exist and cannot also be upserted');
    for(const id of removed)nodes.delete(id);
    for(const node of patch.upsert_nodes)nodes.set(node.id,structuredClone(node));
    const graph=structuredClone(parent);graph.nodes=[...nodes.values()];
    for(const key of optional)if(own(patch,key))graph[key]=patch[key];
    result.workflow=graph;delete result.workflow_patch;
  }
  check((own(result,'workflow'))===own(result,'workflow_sources'),'workflow changes require workflow_sources together');
  if(decision?.action==='change')check(workflowExecutionDigest(result.workflow)!==workflowExecutionDigest(parent),'change must modify the parent graph; use no_change for an identical graph');
  return {proposal:result,decision:decision??null};
}

export function normalizeResponseForRequest(raw,request) {
  const payload=JSON.parse(request.toString());
  const messages=payload.messages?.filter(message=>message.role==='user')??[];
  check(messages.length>=1&&typeof messages[0].content==='string','frozen user input is required');
  const data=JSON.parse(messages[0].content);
  if(data.learning_lane?.name==='task')check(!['workflow_decision','workflow','workflow_patch','workflow_sources',
    'execution_policy','policy_sources'].some(key=>own(raw,key)),'task lane response contains workflow or policy fields');
  return normalizeWorkflowProposal(raw,data.existing_workflow,{requireDecision:data.workflow_review_contract?.require_decision===true}).proposal;
}
