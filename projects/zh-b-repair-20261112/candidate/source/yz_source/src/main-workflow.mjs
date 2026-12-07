import {createHash} from 'node:crypto';
const object=x=>x!==null&&typeof x==='object'&&!Array.isArray(x);
const exact=(x,keys)=>object(x)&&Object.keys(x).sort().join(',')===[...keys].sort().join(',');
const check=(ok,message)=>{if(!ok)throw Error('main workflow: '+message);};
const stable=x=>Array.isArray(x)?x.map(stable):object(x)?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const hash=x=>createHash('sha256').update(JSON.stringify(stable(x))).digest('hex');
const ident=x=>typeof x==='string'&&/^[a-z][a-z0-9_-]{0,47}$/.test(x);
const roles=['converter','planner','monitor','critic'];
export const MAIN_WORKFLOW_LIMITS=Object.freeze({nodes:64,steps:96,role_calls:16,solver_calls:4,model_requests:64});
export const MAIN_CONDITIONS=['always','contract_needed','planner_contract','hld_critic','verification_active','verification_ready',
  'verification_complete','check_ready','has_verification_evidence','audit_supported','pending_semantics','evidence_retrieved','last_role_failed',
  'monitor_latest_ineffective','monitor_stalled'];
const limits={max_steps:[1,96],max_role_calls:[1,16],max_solver_calls:[1,4],max_model_requests:[1,64]};
export function mainNodeEdges(n) {
  if(n.type==='branch')return [n.on_true,n.on_false];
  if(n.type==='solver')return [n.on_action,n.on_done,n.on_fail,n.on_error];
  if(['role','capture_completion','failure_review','review_contract','dispatch','finalize'].includes(n.type))return [n.on_success,n.on_failure];
  if(['recover','yield','retrieve_evidence'].includes(n.type))return [n.next];
  return [];
}
export function validateMainWorkflow(g) {
  check(exact(g,['schema_version','hook','entry',...Object.keys(limits),'nodes'])&&g.schema_version===1&&g.hook==='agent_main','invalid graph fields');
  for(const [k,[lo,hi]] of Object.entries(limits))check(Number.isInteger(g[k])&&g[k]>=lo&&g[k]<=hi,'invalid '+k);
  check(Array.isArray(g.nodes)&&g.nodes.length>0&&g.nodes.length<=64,'invalid node count');
  const nodes=new Map();
  for(const n of g.nodes) {
    check(object(n)&&ident(n.id)&&!nodes.has(n.id),'invalid or duplicate node id');
    let fields=[];
    if(n.type==='role') {
      fields=['role','stage','on_success','on_failure'];check(roles.includes(n.role),'unknown role');
      check(n.role==='planner'?[null,'contract'].includes(n.stage):n.role==='critic'?['plan','verify','check','audit','review','verdict'].includes(n.stage):n.stage===null,'invalid role stage');
    }else if(n.type==='branch') {
      fields=['condition','on_true','on_false'];const c=n.condition;
      check(object(c),'invalid condition');
      if(['role_failed','scheduled'].includes(c.kind))check(exact(c,['kind','role'])&&(c.kind==='scheduled'?roles.slice(0,3):roles).includes(c.role),'invalid role condition');
      else check(exact(c,['kind'])&&MAIN_CONDITIONS.includes(c.kind),'unknown condition');
    }else if(n.type==='solver')fields=['on_action','on_done','on_fail','on_error'];
    else if(['capture_completion','failure_review','review_contract','dispatch'].includes(n.type))fields=['on_success','on_failure'];
    else if(n.type==='finalize'){fields=['mode','on_success','on_failure'];check(['success','solver_success'].includes(n.mode),'invalid terminal mode');}
    else if(n.type==='recover'){fields=['kind','next'];check(['contract','solver_protocol','solver_failure','verification_protocol'].includes(n.kind),'invalid recovery');}
    else if(n.type==='retrieve_evidence') {
      fields=['source','role','max_items','next'];check(['missing_role_evidence','recent_route'].includes(n.source)&&['planner','monitor'].includes(n.role),'invalid retrieval');
      check(Number.isInteger(n.max_items)&&n.max_items>=1&&n.max_items<=4,'invalid retrieval size');
    }else if(n.type==='yield')fields=['next'];
    else check(n.type==='end','unknown node type');
    check(exact(n,['id','type',...fields]),'invalid '+n.type+' fields');nodes.set(n.id,n);
  }
  check(nodes.has(g.entry),'missing entry');
  for(const n of nodes.values())check(mainNodeEdges(n).every(id=>ident(id)&&nodes.has(id)),'dangling edge');
  const reached=new Set(),visit=id=>{if(reached.has(id))return;reached.add(id);mainNodeEdges(nodes.get(id)).forEach(visit);};visit(g.entry);
  check(reached.size===nodes.size,'unreachable nodes');
  const exits=new Set(g.nodes.filter(n=>n.type==='end').map(n=>n.id));
  for(let i=0;i<nodes.size;i++)for(const n of nodes.values())if(mainNodeEdges(n).some(id=>exits.has(id)))exits.add(n.id);
  check(exits.size===nodes.size,'every node must have a path to end');
  check(g.nodes.some(n=>n.type==='solver')&&g.nodes.some(n=>n.type==='dispatch')&&g.nodes.some(n=>n.type==='yield')&&g.nodes.some(n=>n.type==='finalize'),'complete main operations required');
  return {...structuredClone(g),nodes:structuredClone(g.nodes).sort((a,b)=>a.id.localeCompare(b.id))};
}
const b=(id,condition,on_true,on_false)=>({id,type:'branch',condition:typeof condition==='string'?{kind:condition}:condition,on_true,on_false});
const r=(id,role,stage,on_success,on_failure)=>({id,type:'role',role,stage,on_success,on_failure});
const op=(id,type,on_success,on_failure,extra={})=>({id,type,...extra,on_success,on_failure});
// All control edges are data. Host operations perform one native capability each.
export const BASE_MAIN_WORKFLOW=validateMainWorkflow({schema_version:1,hook:'agent_main',entry:'observe_entry',max_steps:96,max_role_calls:16,max_solver_calls:4,max_model_requests:32,nodes:[
  b('observe_entry',{kind:'scheduled',role:'converter'},'convert','contract_needed'),
  r('convert','converter',null,'contract_needed','contract_needed'),
  b('contract_needed','contract_needed','contract_author','monitor_needed'),
  b('contract_author','planner_contract','planner_contract','critic_contract'),
  r('planner_contract','planner','contract','review_contract','retain_contract'),
  op('review_contract','review_contract','monitor_needed','retain_contract'),
  r('critic_contract','critic','plan','monitor_needed','retain_contract'),
  {id:'retain_contract',type:'recover',kind:'contract',next:'monitor_needed'},
  b('monitor_needed',{kind:'scheduled',role:'monitor'},'monitor','plan_needed'),
  r('monitor','monitor',null,'plan_needed','plan_needed'),
  b('plan_needed',{kind:'scheduled',role:'planner'},'plan_semantics','review_pending'),
  b('plan_semantics','pending_semantics','plan_convert','planner'),
  r('plan_convert','converter',null,'plan_semantics','planner'),
  r('planner','planner',null,'review_pending','review_pending'),
  b('review_pending','verification_active','review_mode','solver'),
  b('review_mode','hld_critic','hld_evidence','check_ready'),
  b('hld_evidence','has_verification_evidence','verdict_1','review_recover'),
  r('verdict_1','critic','verdict','verdict_pending_1','review_recover'),
  b('verdict_pending_1','verification_active','verdict_2','verdict_complete'),
  r('verdict_2','critic','verdict','verdict_pending_2','review_recover'),
  b('verdict_pending_2','verification_active','verdict_3','verdict_complete'),
  r('verdict_3','critic','verdict','verdict_pending_3','review_recover'),
  b('verdict_pending_3','verification_active','review_recover','verdict_complete'),
  b('verdict_complete','verification_complete','finish_success','plan_needed'),
  b('check_ready','check_ready','check','checks_finished'),
  r('check','critic','check','check_ready','review_recover'),
  b('checks_finished','verification_ready','audit','solver'),
  r('audit','critic','audit','audit_supported','review_recover'),
  b('audit_supported','audit_supported','review','review_recover'),
  r('review','critic','review','finish_success','review_recover'),
  {id:'review_recover',type:'recover',kind:'verification_protocol',next:'plan_needed'},
  {id:'solver',type:'solver',on_action:'dispatch',on_done:'capture',on_fail:'failure_recover',on_error:'solver_recover'},
  op('capture','capture_completion','needs_verify','solver_recover'),
  b('needs_verify','verification_active','review_pending','verify'),
  r('verify','critic','verify','review_pending','review_recover'),
  {id:'failure_recover',type:'recover',kind:'solver_failure',next:'monitor_needed'},
  {id:'solver_recover',type:'recover',kind:'solver_protocol',next:'solver'},
  op('dispatch','dispatch','await_observation','solver_recover'),
  {id:'await_observation',type:'yield',next:'observe_entry'},
  op('finish_success','finalize','end','review_recover',{mode:'success'}),
  {id:'end',type:'end'}]});

const graph=c=>c.collaborationEvolution?.workflow?.hook==='agent_main'?validateMainWorkflow(c.collaborationEvolution.workflow):null;
const seal=x=>{const {seal:_,...v}=x;x.seal=hash(v);return x;};
const sealed=x=>{if(!object(x))return false;const {seal:s,...v}=x;return hash(v)===s;};
const response=x=>({status:x.status,run_id:x.run_id,frame_id:x.frame_id,reason:x.reason??null,
  steps:x.steps,role_calls:x.role_calls,solver_calls:x.solver_calls});
function abort(c,reason) {
  const x=c.state.mainWorkflowExecution;if(x){x.status='aborted';x.reason=String(reason);x.pending=null;x.supplemental={};seal(x);}
  c.event('main_workflow_aborted',{reason:String(reason),run_id:x?.run_id??null});
  return x?response(x):{status:'aborted',reason:String(reason)};
}
function checked(c,input,allowHalted=false) {
  const g=graph(c),x=c.state.mainWorkflowExecution;
  check(g&&sealed(x),'missing or corrupt run');check(x.graph_hash===hash(g)&&x.version_id===c.collaborationEvolution.version_id,'pinned graph changed');
  check(input?.run_id===x.run_id&&input.frame_id===x.frame_id,'run identity mismatch');
  check(c.state.current===x.frame_id&&c.state.step===x.step,'unexpected observation');
  check(allowHalted||!c.state.halted,'task halted');check(c.collaborationEvolution.mode==='enforce','shadow execution forbidden');
  return {g,x};
}
function errorAt(c,role) {
  const e=c.state.activeRoleErrors?.[role];if(!e||e.step!==c.state.step)return null;
  if(e.frame_id&&e.frame_id!==c.state.current||e.route_id&&e.route_id!==c.planner.state.active)return null;
  const i=c.state.events.findLastIndex(v=>v.type==='role_unavailable'&&v.role===role&&v.step===e.step&&v.reason===e.reason);
  return i>=0&&!c.state.events.slice(i+1).some(v=>v.type==='role_applied'&&v.role===role)?e:null;
}
function archived(c,id) {
  const e=c.state.evidence[id],t=c.state.transitions.find(v=>v.id===id);
  return /^E\d+$/.test(id)&&e?.id===id&&e.executed&&e.complete&&t&&[t.before,t.after].every(fid=>
    c.state.frames.some(f=>f.id===fid&&f.step<=c.state.step)&&e.frame_ids?.includes(fid));
}
function retrieve(c,x,n) {
  let ids=[];const error=errorAt(c,n.role);
  if(n.source==='missing_role_evidence'&&error&&/unknown or missing evidence IDs/.test(error.reason)) {
    const m=error.reason.match(/"invalid_ids"\s*:\s*(\[[^\]]*\])/);if(m)try{ids=JSON.parse(m[1]);}catch{}
  }else if(n.source==='recent_route')ids=c.state.transitions.slice().reverse().filter(t=>c.state.evidence[t.id]?.semanticRoute===c.planner.state.active).map(t=>t.id);
  const supplied=c.state.supplied[n.role]?.frame_id===c.state.current?c.state.supplied[n.role].evidence_ids:[];
  const old=x.supplemental[n.role]??[];
  ids=[...new Set(ids)].filter(id=>typeof id==='string'&&archived(c,id)&&!supplied.includes(id)&&!old.includes(id)).slice(0,Math.min(n.max_items,4-old.length));
  x.last_retrieved=ids;x.supplemental[n.role]=[...old,...ids];if(n.source==='missing_role_evidence'&&ids.length)x.retry_evidence[n.role]=ids;
  c.event('main_workflow_evidence_retrieved',{run_id:x.run_id,node_id:n.id,role:n.role,evidence_ids:ids,archive_only:true});
}
// Expose accepted semantic feedback to graph branches without manufacturing a
// scheduling decision. Identical pixels alone cannot establish a failed action.
// Bind the feedback to the current observation, route and unresolved native
// recovery item so a route switch or an already repaired action cannot revive it.
function currentSemanticRecovery(c) {
  const s=c.state,feedback=s.feedback.at(-1),id=s.recent.at(-1),route=c.planner.state.active;
  if(!c.adaptiveRecovery||s.halted||s.pendingAction||!route||c.verification.state.phase==='verified')return null;
  if(feedback?.role!=='monitor'||feedback.step!==s.step||s.lastMonitor!==s.step||
      feedback.latest_action?.outcome!=='ineffective'||feedback.latest_action.evidence_id!==id||
      !feedback.evidence_ids.includes(id))return null;
  const applied=s.events.findLastIndex(e=>e.type==='role_applied'&&e.role==='monitor'&&e.step===s.step);
  if(applied<0||errorAt(c,'monitor')||s.events.slice(applied+1).some(e=>
    ['semantic_route_selected','semantic_route_switch_proposed'].includes(e.type)&&e.from!==e.to))return null;
  const evidence=s.evidence[id],transition=s.transitions.at(-1);
  if(!archived(c,id)||evidence.semanticRoute!==route||!['success','unknown'].includes(evidence.receipt_status)||
      transition?.id!==id||transition.after!==s.current)return null;
  if(!s.recoveryItems.some(item=>item.status==='pending'&&item.step===s.step&&item.evidence_id===id))return null;
  return feedback;
}
function condition(c,x,q) {
  const v=c.verification.state;
  switch(q.kind) {
    case 'always':return true;
    case 'scheduled':return !!c.schedule()[{planner:'plan',monitor:'monitor',converter:'converter'}[q.role]];
    case 'contract_needed':return !c.state.contractReady;
    case 'planner_contract':return c.plannerContract;
    case 'hld_critic':return c.hldCritic;
    case 'verification_active':return ['verifying','review_ready'].includes(v.phase);
    case 'verification_ready':return v.phase==='review_ready';
    case 'verification_complete':return v.phase==='verified';
    case 'check_ready':{const p=v.checks.find(k=>k.status==='pending');return v.phase==='verifying'&&!!p?.evidence_ids.length&&p.last_review_step!==c.state.step;}
    case 'has_verification_evidence':return v.checks.some(k=>k.evidence_ids.length>0);
    case 'audit_supported':return c.state.completionAudit?.frame===c.state.current&&c.state.completionAudit?.decision==='supported';
    case 'pending_semantics':return c.semantic.state.current?.frame_id!==c.state.current||c.semantic.pending(c.state.transitions).length>0;
    case 'role_failed':return !!errorAt(c,q.role);
    case 'evidence_retrieved':return x.last_retrieved.length>0;
    case 'last_role_failed':return x.last_role_failed===true;
    case 'monitor_latest_ineffective':return !!currentSemanticRecovery(c);
    case 'monitor_stalled':{
      const feedback=currentSemanticRecovery(c);
      return !!feedback&&['stalled','regression'].includes(feedback.verdict)&&
        new Set(feedback.evidence_ids.filter(id=>archived(c,id)&&
          c.state.evidence[id].semanticRoute===c.planner.state.active&&
          ['success','unknown'].includes(c.state.evidence[id].receipt_status))).size>=2;
    }
    default:throw Error('unknown condition');
  }
}
function roleGuard(c,n) {
  if(n.role==='planner'&&n.stage===null) {
    if(!c.state.contractReady)return 'contract_required';
    if(c.routeExecution?.pending()||c.routeExecution?.needsReview())return 'route_review_required';
    if(['verifying','review_ready'].includes(c.verification.state.phase))return 'verification_pending';
  }
  if(n.role==='monitor'&&!c.state.transitions.length)return 'no_executed_transition';
  if(n.role==='critic'&&n.stage!=='plan'&&!c.state.contractReady)return 'contract_required';
  if(n.role==='critic'&&n.stage==='verify'&&c.state.completionCandidate?.frame!==c.state.current)return 'completion_candidate_required';
  if(n.role==='critic'&&['verdict','check'].includes(n.stage)&&!['verifying','review_ready'].includes(c.verification.state.phase))return 'verification_not_active';
  if(n.role==='critic'&&n.stage==='review'&&c.verification.state.phase!=='review_ready')return 'verification_not_ready';
  return null;
}
export function restoreMainWorkflow(c) {
  const x=c.state.mainWorkflowExecution;if(!x)return;
  const g=graph(c);check(g&&sealed(x)&&x.version_id===c.collaborationEvolution.version_id&&x.graph_hash===hash(g),'invalid workflow checkpoint');
  check(['ready','operation','waiting_observation','terminal','aborted'].includes(x.status),'invalid checkpoint status');
  if(['ready','operation'].includes(x.status))abort(c,'checkpoint_inflight_requires_reconciliation');
}
export function mainStart(c,input={}) {
  try {
    const g=graph(c);if(!g)return {status:'disabled'};
    check(exact(input,[])||exact(input,['hook'])&&input.hook==='agent_main','invalid start input');
    if(c.collaborationEvolution.mode==='shadow')return {status:'disabled',reason:'shadow'};
    check(c.activeVerification&&c.adaptiveRecovery,'main workflow requires active verification and adaptive recovery');
    check(c.state.current,'observation required');
    let x=c.state.mainWorkflowExecution;
    if(x) {
      check(sealed(x)&&x.graph_hash===hash(g)&&x.version_id===c.collaborationEvolution.version_id,'pinned execution mismatch');
      if(x.status==='terminal'||x.status==='aborted')return response(x);
      if(x.status==='waiting_observation') {
        if(x.frame_id===c.state.current)return response(x);
        check(!c.state.pendingAction&&c.state.step>x.step,'dispatched action has no new observation');
        x.frame_id=c.state.current;x.step=c.state.step;x.status='ready';x.steps=0;x.role_calls=0;x.solver_calls=0;
        x.pending=null;x.supplemental={};x.retry_evidence={};x.retry_used={};x.role_failure_stages={};x.last_retrieved=[];x.last_role_failed=null;seal(x);
        c.event('main_workflow_resumed',{run_id:x.run_id,frame_id:x.frame_id,cursor:x.cursor});return response(x);
      }
      return abort(c,'duplicate_start_without_observation');
    }
    check(!c.state.pendingAction&&!c.state.halted,'fresh observation required');
    x={schema_version:1,version_id:c.collaborationEvolution.version_id,graph_hash:hash(g),run_id:hash([c.taskId,c.collaborationEvolution.version_id,'main']),
      frame_id:c.state.current,step:c.state.step,cursor:g.entry,status:'ready',steps:0,role_calls:0,solver_calls:0,
      pending:null,supplemental:{},retry_evidence:{},retry_used:{},role_failure_stages:{},last_retrieved:[],last_role_failed:null,reason:null};
    c.state.mainWorkflowExecution=seal(x);c.event('main_workflow_started',{run_id:x.run_id,graph_hash:x.graph_hash,frame_id:x.frame_id});return response(x);
  }catch(e){return abort(c,e.message);}
}
export function mainNext(c,input) {
  try {
    const {g,x}=checked(c,input,true);if(['waiting_observation','terminal','aborted'].includes(x.status))return response(x);
    check(x.status==='ready'&&!x.pending,'operation already issued');
    const map=new Map(g.nodes.map(n=>[n.id,n]));
    while(x.status==='ready') {
      const n=map.get(x.cursor);check(n,'unknown cursor');
      if(n.type==='end') {
        check(c.state.halted&&c.state.events.some(e=>e.type==='completion_requested'&&e.allowed||e.type==='failure_requested'&&e.allowed),'end requires native terminal gate');
        x.status='terminal';seal(x);c.event('main_workflow_terminal',{run_id:x.run_id});return response(x);
      }
      check(!c.state.halted,'task halted before graph end');check(x.steps<g.max_steps,'step limit');x.steps++;
      if(n.type==='branch') {const yes=condition(c,x,n.condition);x.cursor=yes?n.on_true:n.on_false;c.event('main_workflow_branch',{run_id:x.run_id,node_id:n.id,matched:yes,next:x.cursor});}
      else if(n.type==='retrieve_evidence'){retrieve(c,x,n);x.cursor=n.next;}
      else if(n.type==='yield') {
        check(!!c.state.pendingAction,'yield requires dispatched action');x.cursor=n.next;x.status='waiting_observation';seal(x);
        c.event('main_workflow_yield',{run_id:x.run_id,frame_id:x.frame_id,next:x.cursor});return response(x);
      }else {
        check(!c.state.pendingAction,'observation required before another operation');
        let retry=false,ids=[];
        if(n.type==='role') {
          const guard=roleGuard(c,n),previousStage=x.role_failure_stages?.[n.role];
          const err=previousStage===undefined||previousStage===n.stage?errorAt(c,n.role):null;ids=x.retry_evidence[n.role]??[];
          retry=!!err&&n.role==='planner'&&n.stage===null&&!x.retry_used.planner&&ids.length>0;
          if(guard||(err&&!retry)) {x.last_role_failed=true;x.cursor=n.on_failure;c.event('main_workflow_role_skipped',{run_id:x.run_id,node_id:n.id,role:n.role,stage:n.stage,reason:guard??'unchanged_failed_context'});continue;}
          check(x.role_calls<g.max_role_calls,'role call limit');x.role_calls++;if(retry)x.retry_used.planner=true;
        }
        if(n.type==='review_contract'){check(x.role_calls<g.max_role_calls,'role call limit');x.role_calls++;}
        if(n.type==='solver'){check(!c.routeExecution?.needsReview(),'solver requires pending route review');check(x.solver_calls<g.max_solver_calls,'solver call limit');x.solver_calls++;}
        const token=hash([x.run_id,x.frame_id,n.id,x.steps]);
        x.pending={token,node_id:n.id,type:n.type,role:n.role??null,stage:n.stage??null,event_index:c.state.events.length};x.status='operation';seal(x);
        const operation={type:n.type,node_id:n.id};
        for(const k of ['role','stage','mode','kind'])if(Object.hasOwn(n,k))operation[k]=n[k];
        if(n.type==='role')Object.assign(operation,{retry_after_retrieval:retry,evidence_ids:retry?ids:[]});
        const {type:operation_type,...detail}=operation;
        c.event('main_workflow_operation',{run_id:x.run_id,frame_id:x.frame_id,token,operation_type,...detail});
        return {...response(x),token,operation};
      }
    }
  }catch(e){return abort(c,e.message);}
}
export function mainRecord(c,input) {
  try {
    const {g,x}=checked(c,input,true),p=x.pending;
    check(exact(input,['run_id','frame_id','token','outcome'])&&x.status==='operation'&&p?.token===input.token,'invalid or consumed result token');
    const n=g.nodes.find(n=>n.id===p.node_id),events=c.state.events.slice(p.event_index);
    const outcomes=n.type==='solver'?['action','done','fail','error']:['success','failure'];check(outcomes.includes(input.outcome),'invalid operation outcome');
    if(n.type==='role') {
      const accepted=events.some(e=>(e.type==='role_applied'&&e.role===n.role&&(e.stage??null)===n.stage||e.type==='contract_proposed'&&n.role==='planner'&&n.stage==='contract'||e.type==='critic_evidence_requested'&&n.role==='critic'&&n.stage==='verdict')&&e.step===x.step);
      check((input.outcome==='success')===accepted,'role result differs from native acceptance');
      check(input.outcome==='success'||!!errorAt(c,n.role),'role failure requires native error');
      x.last_role_failed=input.outcome!=='success';
      x.role_failure_stages??={};
      if(input.outcome==='success')delete x.role_failure_stages[n.role];else x.role_failure_stages[n.role]=n.stage;
    }
    if(n.type==='review_contract'&&input.outcome==='success')check(events.some(e=>e.type==='role_applied'&&e.role==='planner'&&e.stage==='contract'),'contract review lacks accepted native contract');
    if(n.type==='capture_completion'&&input.outcome==='success')check(events.some(e=>e.type==='completion_candidate_recorded'),'completion lacks native candidate');
    if(n.type==='failure_review'&&input.outcome==='success'&&c.goalPolicyV061)check(events.some(e=>e.type==='failure_review_recorded'&&e.decision==='fail'),'failure lacks native review');
    if(n.type==='dispatch'&&input.outcome==='success')check(c.state.pendingAction&&events.some(e=>e.type==='action_dispatched'),'dispatch lacks native action');
    if(n.type==='finalize'&&input.outcome==='success')check(c.state.halted&&events.some(e=>e.type==='completion_requested'&&e.allowed),'terminal result lacks native gate');
    x.cursor=n.type==='solver'?n['on_'+input.outcome]:n.type==='recover'?n.next:n[input.outcome==='success'?'on_success':'on_failure'];
    x.pending=null;x.status='ready';seal(x);c.event('main_workflow_operation_completed',{run_id:x.run_id,node_id:n.id,operation_type:n.type,role:n.role??null,stage:n.stage??null,outcome:input.outcome,next:x.cursor});return response(x);
  }catch(e){return abort(c,e.message);}
}
export function mainWorkflowEvidence(c,role) {
  const x=c.state.mainWorkflowExecution;if(!x||x.frame_id!==c.state.current||x.status==='aborted'||c.collaborationEvolution?.mode!=='enforce')return [];
  if(!sealed(x)||x.graph_hash!==hash(graph(c)))return [];
  return (x.supplemental[role]??[]).filter(id=>archived(c,id));
}
