import {createHash} from 'node:crypto';
import {validateMainWorkflow} from './main-workflow.mjs';

const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).sort().join(',')===[...keys].sort().join(',');
const check=(ok,message)=>{if(!ok)throw Error('workflow: '+message);};
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const hash=x=>createHash('sha256').update(JSON.stringify(stable(x))).digest('hex');
const ident=x=>typeof x==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(x);
const roles=['planner','monitor','converter'];
const retrievalRoles=['planner','monitor'];
export const WORKFLOW_LIMITS=Object.freeze({nodes:16,steps:24,role_calls:3,role_calls_per_role:2,evidence_items:4});

// This is a small executable graph language. Nodes and edges are learned data;
// the interpreter owns effects, bounds, evidence provenance and native gates.
export function validateWorkflow(input) {
  if(input==null)return null;
  if(input.hook==='agent_main')return validateMainWorkflow(input);
  check(exact(input,['schema_version','hook','entry','max_steps','max_role_calls','nodes'])&&input.schema_version===1&&
    input.hook==='before_solver','invalid graph fields or hook');
  check(Number.isInteger(input.max_steps)&&input.max_steps>=1&&input.max_steps<=WORKFLOW_LIMITS.steps,'invalid step limit');
  check(Number.isInteger(input.max_role_calls)&&input.max_role_calls>=0&&input.max_role_calls<=WORKFLOW_LIMITS.role_calls,'invalid role limit');
  check(Array.isArray(input.nodes)&&input.nodes.length>0&&input.nodes.length<=WORKFLOW_LIMITS.nodes,'invalid node count');
  const edges=new Map();
  for(const node of input.nodes) {
    check(object(node)&&ident(node.id)&&!edges.has(node.id),'invalid or duplicate node id');
    let next=[];
    if(node.type==='end')check(exact(node,['id','type']),'invalid end node');
    else if(node.type==='branch') {
      check(exact(node,['id','type','condition','on_true','on_false']),'invalid branch node');
      const c=node.condition;
      check(object(c),'invalid condition');
      if(c.kind==='role_failed')check(exact(c,['kind','role'])&&roles.includes(c.role),'invalid role condition');
      else check(exact(c,['kind'])&&['always','evidence_retrieved','last_role_failed','pending_semantics'].includes(c.kind),'unknown condition');
      next=[node.on_true,node.on_false];
    } else if(node.type==='role') {
      check(exact(node,['id','type','role','on_success','on_failure'])&&roles.includes(node.role),'invalid role node');
      next=[node.on_success,node.on_failure];
    } else if(node.type==='retrieve_evidence') {
      check(exact(node,['id','type','source','role','max_items','next'])&&
        ['missing_role_evidence','recent_route'].includes(node.source)&&retrievalRoles.includes(node.role),'invalid retrieval node');
      check(Number.isInteger(node.max_items)&&node.max_items>0&&node.max_items<=WORKFLOW_LIMITS.evidence_items,'invalid retrieval limit');
      next=[node.next];
    } else check(false,'unknown node type');
    check(next.every(ident),'invalid edge');edges.set(node.id,next);
  }
  check(edges.has(input.entry),'entry node missing');
  check([...edges.values()].flat().every(id=>edges.has(id)),'dangling edge');
  const reachable=new Set(),visit=id=>{if(reachable.has(id))return;reachable.add(id);for(const next of edges.get(id))visit(next);};
  visit(input.entry);check(reachable.size===edges.size,'unreachable node');
  // Cycles are permitted, but every node must have a structural exit to end.
  const exits=new Set(input.nodes.filter(n=>n.type==='end').map(n=>n.id));
  for(let n=0;n<input.nodes.length;n++)for(const [id,next] of edges)if(next.some(v=>exits.has(v)))exits.add(id);
  check(exits.size===edges.size,'every node needs a reachable end');
  return {...structuredClone(input),nodes:structuredClone(input.nodes).sort((a,b)=>a.id.localeCompare(b.id))};
}

const graphOf=c=>validateWorkflow(c.collaborationEvolution?.workflow);
const seal=run=>{const {seal:_,...body}=run;run.seal=hash(body);return run;};
const sealed=run=>{if(!object(run))return false;const {seal:s,...body}=run;return s===hash(body);};
const result=run=>({status:run.status==='done'?'done':'ready',run_id:run.run_id,frame_id:run.frame_id,
  ...(run.status==='done'?{outcome:run.outcome,reason:run.reason}:{}),steps:run.steps,role_calls:run.role_calls});
function finish(c,run,outcome,reason) {
  run.status='done';run.outcome=outcome;run.reason=reason;run.pending=null;
  if(outcome==='aborted')run.supplemental={};
  seal(run);c.event('workflow_finished',{run_id:run.run_id,version_id:run.version_id,frame_id:run.frame_id,
    outcome,reason,steps:run.steps,role_calls:run.role_calls});
  return result(run);
}
function fail(c,error) {
  const reason=String(error.message??error).slice(0,300),run=c.state.workflowExecution;
  if(object(run))return finish(c,run,'aborted',reason);
  c.event('workflow_rejected',{reason});return {status:'done',outcome:'aborted',reason};
}
function boundaryGuard(c) {
  if(!c.state.contractReady)return 'contract_required';
  if(c.activeVerification&&['verifying','review_ready','verified'].includes(c.verification.state.phase))return 'verification';
  if(c.routeExecution?.pending())return 'route_execution';
  if(c.controls?.state.activeExperiment)return 'active_experiment';
  return null;
}
function checkedRun(c,input) {
  const graph=graphOf(c),run=c.state.workflowExecution;
  check(graph&&object(run)&&sealed(run),'missing or corrupted execution state');
  check(object(input)&&input.run_id===run.run_id&&input.frame_id===run.frame_id,'run or frame mismatch');
  check(run.version_id===c.collaborationEvolution.version_id&&run.graph_hash===hash(graph),'pinned graph mismatch');
  check(run.frame_id===c.state.current&&run.step===c.state.step,'observation changed during workflow');
  check(!c.state.halted&&!c.state.pendingAction,'task halted or action already proposed');
  check(c.collaborationEvolution.mode==='enforce','shadow cannot execute');
  check(Number.isInteger(run.steps)&&run.steps>=0&&run.steps<=graph.max_steps&&
    Number.isInteger(run.role_calls)&&run.role_calls>=0&&run.role_calls<=graph.max_role_calls,'corrupted execution counters');
  return {run,graph};
}

// Only errors still active at this observation and route may trigger recovery.
export function workflowRoleError(c,role) {
  const error=c.state.activeRoleErrors?.[role];if(!error||error.step!==c.state.step)return null;
  if(error.frame_id!==undefined&&error.frame_id!==c.state.current)return null;
  if(error.route_id!==undefined&&error.route_id!==c.planner.state.active)return null;
  const events=c.state.events,index=events.findLastIndex(e=>e.type==='role_unavailable'&&e.role===role&&e.step===error.step&&e.reason===error.reason);
  if(index<0)return null;
  if(events.slice(index+1).some(e=>(e.type==='role_applied'&&e.role===role)||
    (['semantic_route_selected','semantic_route_switch_proposed'].includes(e.type)&&e.from!==e.to)))return null;
  return error;
}
function archived(c,id) {
  const evidence=c.state.evidence[id],transition=c.state.transitions.find(t=>t.id===id);
  return /^E\d+$/.test(id)&&evidence?.id===id&&evidence.executed&&evidence.complete&&transition&&
    [transition.before,transition.after].every(fid=>c.state.frames.some(f=>f.id===fid&&f.step<=c.state.step))&&
    evidence.frame_ids?.includes(transition.before)&&evidence.frame_ids?.includes(transition.after);
}
function missingIds(c,role) {
  const error=workflowRoleError(c,role);if(!error)return [];
  // Parse the production validator's invalid_ids list, not allowed_ids or an
  // arbitrary E-shaped token mentioned in the model's prose.
  const match=error.reason.match(/"invalid_ids"\s*:\s*(\[[^\]]*\])/);
  if(!match||!/unknown or missing evidence IDs/.test(error.reason))return [];
  try {const ids=JSON.parse(match[1]);return Array.isArray(ids)?[...new Set(ids)].filter(id=>typeof id==='string'&&archived(c,id)):[];}catch{return [];}
}
function retrieve(c,run,node) {
  const visible=c.state.supplied[node.role]?.frame_id===c.state.current?c.state.supplied[node.role].evidence_ids:[];
  const existing=run.supplemental[node.role]??[];
  let requested=node.source==='missing_role_evidence'?missingIds(c,node.role):
    c.state.transitions.slice().reverse().filter(t=>c.state.evidence[t.id]?.semanticRoute===c.planner.state.active).map(t=>t.id);
  requested=requested.filter(id=>archived(c,id)&&!visible.includes(id)&&!existing.includes(id))
    .slice(0,Math.min(node.max_items,WORKFLOW_LIMITS.evidence_items-existing.length));
  run.supplemental[node.role]=[...existing,...requested];run.last_retrieved=requested;
  if(node.source==='missing_role_evidence'&&requested.length)run.retry_evidence[node.role]=requested;
  c.event('workflow_evidence_retrieved',{run_id:run.run_id,node_id:node.id,frame_id:run.frame_id,
    role:node.role,source:node.source,evidence_ids:requested,archive_only:true});
}
function condition(c,run,value) {
  if(value.kind==='always')return true;
  if(value.kind==='role_failed')return !!workflowRoleError(c,value.role);
  if(value.kind==='evidence_retrieved')return run.last_retrieved.length>0;
  if(value.kind==='last_role_failed')return run.last_role_failed===true;
  return c.semantic.pending(c.state.transitions).length>0;
}

export function restoreWorkflowExecution(c) {
  const run=c.state.workflowExecution;if(!run)return;
  const graph=graphOf(c);
  check(graph&&sealed(run)&&run.schema_version===1&&run.version_id===c.collaborationEvolution.version_id&&
    run.graph_hash===hash(graph),'checkpoint workflow or checksum mismatch');
  check(['ready','pending','done'].includes(run.status),'invalid checkpoint workflow status');
  // A process restart cannot know whether an issued role completed externally.
  // Never reissue that invocation, or restart the graph at the same frame.
  if(run.status!=='done')finish(c,run,'aborted','checkpoint_resume_requires_new_observation');
}
export function workflowStart(c,input={hook:'before_solver'}) {
  try {
    const graph=graphOf(c);if(!graph)return {status:'disabled'};
    check(exact(input,['hook'])&&input.hook==='before_solver','unsupported hook');
    const previous=c.state.workflowExecution;
    if(previous) {
      check(sealed(previous),'corrupted execution state');
      if(previous.frame_id===c.state.current) {
        if(previous.status!=='done')return finish(c,previous,'aborted','duplicate_start');
        return {...result(previous),reason:'already_run'};
      }
      if(previous.status!=='done')finish(c,previous,'aborted','observation_changed');
    }
    check(c.state.current&&!c.state.halted&&!c.state.pendingAction,'observation boundary required');
    const run={schema_version:1,version_id:c.collaborationEvolution.version_id,graph_hash:hash(graph),
      run_id:hash([c.taskId,c.collaborationEvolution.version_id,c.state.current]),frame_id:c.state.current,step:c.state.step,
      status:'ready',outcome:null,reason:null,cursor:graph.entry,steps:0,role_calls:0,role_counts:{},retry_used:{},
      supplemental:{},retry_evidence:{},last_retrieved:[],last_role_failed:null,pending:null};
    c.state.workflowExecution=seal(run);
    c.event('workflow_started',{run_id:run.run_id,version_id:run.version_id,graph_hash:run.graph_hash,
      frame_id:run.frame_id,hook:graph.hook,mode:c.collaborationEvolution.mode});
    if(c.collaborationEvolution.mode==='shadow')return finish(c,run,'completed','shadow_no_execution');
    const guard=boundaryGuard(c);if(guard)return finish(c,run,'completed','boundary_guard:'+guard);
    return result(run);
  }catch(error){return fail(c,error);}
}
export function workflowNext(c,input) {
  try {
    const {run,graph}=checkedRun(c,input);
    if(run.status==='done')return result(run);
    const guard=boundaryGuard(c);if(guard)return finish(c,run,'completed','boundary_guard:'+guard);
    check(run.status==='ready'&&!run.pending,'unrecorded operation cannot be replayed');
    const nodes=new Map(graph.nodes.map(n=>[n.id,n]));
    while(run.status==='ready') {
      const node=nodes.get(run.cursor);check(node,'unknown cursor');
      if(node.type==='end')return finish(c,run,'completed','end');
      if(run.steps>=graph.max_steps)return finish(c,run,'aborted','step_limit');
      run.steps++;
      if(node.type==='branch') {
        const matched=condition(c,run,node.condition);run.cursor=matched?node.on_true:node.on_false;
        c.event('workflow_branch',{run_id:run.run_id,node_id:node.id,matched,next:run.cursor});
      }else if(node.type==='retrieve_evidence') {retrieve(c,run,node);run.cursor=node.next;}
      else if(node.type==='role') {
        if(run.role_calls>=graph.max_role_calls||(run.role_counts[node.role]??0)>=WORKFLOW_LIMITS.role_calls_per_role)
          return finish(c,run,'aborted','role_call_limit');
        const error=workflowRoleError(c,node.role),retryIds=run.retry_evidence[node.role]??[];
        const retry=!!error&&node.role==='planner'&&!run.retry_used[node.role]&&retryIds.length>0;
        // Repeating an unchanged failed role would bypass host deduplication.
        if(error&&!retry) {
          run.last_role_failed=true;run.cursor=node.on_failure;
          c.event('workflow_role_skipped',{run_id:run.run_id,node_id:node.id,role:node.role,reason:'unchanged_failed_context'});
          continue;
        }
        run.role_calls++;run.role_counts[node.role]=(run.role_counts[node.role]??0)+1;
        if(retry)run.retry_used[node.role]=true;
        const token=hash([run.run_id,node.id,run.steps,run.role_calls]);
        run.pending={token,node_id:node.id,role:node.role,event_index:c.state.events.length,
          retry_after_retrieval:retry,evidence_ids:retry?retryIds:[]};run.status='pending';seal(run);
        c.event('workflow_role_requested',{run_id:run.run_id,node_id:node.id,role:node.role,token,
          retry_after_retrieval:retry,evidence_ids:run.pending.evidence_ids});
        return {status:'operation',run_id:run.run_id,frame_id:run.frame_id,token,
          operation:{type:'role',role:node.role,retry_after_retrieval:retry,evidence_ids:[...run.pending.evidence_ids]}};
      }
    }
    return result(seal(run));
  }catch(error){return fail(c,error);}
}
export function workflowRecord(c,input) {
  try {
    const {run,graph}=checkedRun(c,input);
    check(exact(input,['run_id','frame_id','token','ok',...(Object.hasOwn(input,'skipped')?['skipped']:[])])&&
      typeof input.ok==='boolean'&&(!Object.hasOwn(input,'skipped')||typeof input.skipped==='boolean'),'invalid role result');
    check(run.status==='pending'&&run.pending?.token===input.token,'unknown or consumed operation token');
    const pending=run.pending,node=graph.nodes.find(n=>n.id===pending.node_id);
    const applied=c.state.events.slice(pending.event_index).some(e=>e.type==='role_applied'&&e.role===pending.role&&e.step===run.step&&e.stage==null);
    check(!input.ok||applied,'success requires native role acceptance');
    check(input.ok||!applied,'accepted role cannot be recorded as failure');
    check(input.ok||input.skipped===true||workflowRoleError(c,pending.role),'failure requires native role error or explicit skip');
    run.last_role_failed=!input.ok;run.cursor=input.ok?node.on_success:node.on_failure;run.pending=null;run.status='ready';seal(run);
    c.event('workflow_role_completed',{run_id:run.run_id,node_id:node.id,role:node.role,token:input.token,
      ok:input.ok,skipped:input.skipped===true,next:run.cursor});return result(run);
  }catch(error){return fail(c,error);}
}
export function workflowEvidence(c,role) {
  const run=c.state.workflowExecution;
  if(!run||c.collaborationEvolution?.mode!=='enforce'||run.frame_id!==c.state.current||run.step!==c.state.step||run.outcome==='aborted')return [];
  try {
    check(sealed(run),'corrupted evidence supplement');
    check(run.graph_hash===hash(graphOf(c))&&run.version_id===c.collaborationEvolution.version_id,'pinned supplement mismatch');
    return (run.supplemental[role]??[]).filter(id=>archived(c,id));
  }catch(error){fail(c,error);return [];}
}
