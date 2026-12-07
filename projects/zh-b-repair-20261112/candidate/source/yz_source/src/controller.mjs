import {validObservation, supportsFrame, selectedEvidence, evidenceCatalog, rememberAssessments} from './evidence-router.mjs';
import { TaskMemory } from '../frozen-hld-v8/src/memory.mjs';
import { normalizePlan } from '../frozen-hld-v8/src/semantic-planner.mjs';
import { GUIPlanner } from './gui-planner.mjs';
import { Verification } from './verification.mjs';
import { configuration, digest } from '../frozen-hld-v8/src/policy.mjs';
import { VisualEvidence } from './visual-evidence.mjs';
import { PROMPTS, SOLVER_RULES, SEMANTIC_TRACE_RULES, VERIFICATION_RULES, RECOVERY_RULES, SHARED_EVIDENCE_RULES } from './prompts.mjs';
import { SemanticTrace } from './semantic-trace.mjs';
import {criticPayload,retrieveTransient,PLANNER_CONTRACT} from './critic-evidence.mjs';
import {reviewKey,validateVerdict,HLD_GUI_VERDICT} from './hld-critic.mjs';
import {GUIContext,contextLimits,reserveMemories,solverContext,CONTEXT_RULES} from './gui-context.mjs';
import {RouteExecution,executionDecision,switchContract,EXECUTION_RULES} from './route-execution.mjs';
import {GUIControls} from './gui-controls.mjs';
import {CONTROL_RULES} from './gui-control-prompts.mjs';
import {CRITIC_CONDITION_RULES} from './critic-conditions.mjs';
import {GOAL_POLICY_V061} from './goal-policy.mjs';
import {ContextEvolution,validateContextEvolution} from './context-evolution.mjs';
import {validateHarnessConfig} from './harness-policy.mjs';
import {rankHarnessMemories,organizeHarnessInformation,harnessDecision} from './harness-context.mjs';
import {validateCollaborationConfig,retrieveExperiences,validateReviews,COLLABORATION_RULES,COLLABORATION_REVIEW_RULES} from './collaboration-experience.mjs';
import {runtimePolicyContext,applyRuntimePolicy} from './runtime-policy.mjs';
import {workflowStart,workflowNext,workflowRecord,workflowEvidence,restoreWorkflowExecution} from './workflow-evolution.mjs';
import {mainStart,mainNext,mainRecord,mainWorkflowEvidence,restoreMainWorkflow} from './main-workflow.mjs';
import {currentSemantic,emptyLocalArchive,projectTaskLocalPayload,localOnlyPrompt} from './task-local-boundary.mjs';

const txt = x => typeof x === 'string' && x.trim().length > 0;
const check = (condition, message) => { if (!condition) throw new Error(message); };
const clone = structuredClone;
const safelyRecent=(at,now,interval)=>Number.isInteger(at)&&now-at<=interval+1;
export class SUZController {
  constructor({ taskId, instruction, monitorEvery = 2, routeWindow = 8, semanticCompletionAudit = false, activeVerification=false, routeFeedback=false, adaptiveRecovery=false, hldCritic=false, plannerContract=false, reliableEvidence=false, structuredContext=false, routeExecution=false, hldControls=false, goalPolicyV061=false, contextBudget={}, contextEvolution=null, harnessEvolution=null, collaborationEvolution=null, taskMemoryEnabled=true, state = null }) {
    check(txt(taskId) && txt(instruction), 'task identity and original instruction required');
    check(Number.isInteger(monitorEvery) && monitorEvery > 0 && Number.isInteger(routeWindow) && routeWindow > 0, 'invalid schedule');
    this.taskId = taskId; this.instruction = instruction; this.monitorEvery = monitorEvery;
    this.structuredContext=structuredContext;this.contextBudget=contextLimits(contextBudget);
    this.adaptiveRecovery=adaptiveRecovery;
    this.goalPolicyV061=goalPolicyV061;
    this.hldCritic=hldCritic;this.plannerContract=plannerContract;this.reliableEvidence=reliableEvidence;
    check(!hldCritic||(activeVerification&&adaptiveRecovery),'HLD Critic requires active verification and adaptive recovery');
    this.semanticCompletionAudit=semanticCompletionAudit||activeVerification;
    this.activeVerification=activeVerification;this.routeFeedbackEnabled=routeFeedback;
    const version=activeVerification||routeFeedback?3:2;
    this.state = state ?? { version, taskId, instruction, step: -1, current: null, frames: [], transitions: [],
      evidence: {}, pendingAction: null, recent: [], obligations: [{id:'G0',quote:instruction,predicate:instruction}],
      contractReady:false, review:null, diagnosis:null, lastMonitor:-1, lastPlan:-1, lastConverterAttemptFrame:null, roleErrors:[], events:[],
      supplied:{}, feedback:[], memoryEffects:[], activeRoleErrors:{}, halted:null };
    check(this.state.version === version && this.state.taskId === taskId && this.state.instruction === instruction, 'incompatible or cross-task checkpoint rejected');
    this.state.reliableEvidence=reliableEvidence;this.state.goalEvidence??={};this.state.requestedEvidence??=[];
    this.state.lastPotentialWriteStep??=0;
    if(goalPolicyV061)this.state.methodVersion='0.6.1';
    this.state.activeRoleErrors??={};this.state.transientFrames??=[];
    this.state.routeFeedback??=[];this.state.goalIssues??={};
    this.state.recoveryItems??=[];this.state.memoryOutcomes??=[];
    if(hldCritic)this.state.criticControl??={blocked:{},schema:1};
    this.verification=new Verification(this.state.verification??null,adaptiveRecovery);
    this.semantic = new SemanticTrace({taskId,state:this.state.semanticTrace??null});
    check(typeof taskMemoryEnabled==='boolean','task memory switch must be boolean');
    check(this.state.taskMemoryEnabled===undefined||this.state.taskMemoryEnabled===taskMemoryEnabled,'task memory ablation differs from checkpoint');
    check(taskMemoryEnabled||!(this.state.memory?.items?.length),'memory-disabled arm requires a fresh empty memory');
    this.taskMemoryEnabled=taskMemoryEnabled;this.state.taskMemoryEnabled=taskMemoryEnabled;
    this.memory = new TaskMemory(this.state.memory);
    this.guiContext=structuredContext?new GUIContext(taskId,this.state.guiContext??null):null;
    this.harnessEvolution=validateHarnessConfig(harnessEvolution);
    check(!this.harnessEvolution||(!contextEvolution&&structuredContext&&adaptiveRecovery),
      'harness evolution requires structured context, adaptive recovery and exclusive policy ownership');
    if(state)check(JSON.stringify(state.harnessEvolution??null)===JSON.stringify(this.harnessEvolution),
      'harness policy is pinned for the lifetime of a task');
    this.collaborationEvolution=validateCollaborationConfig(collaborationEvolution);
    check(!this.collaborationEvolution||(!contextEvolution&&!harnessEvolution&&structuredContext&&adaptiveRecovery),
      'collaboration evolution requires structured context, adaptive recovery and exclusive policy ownership');
    if(state)check(JSON.stringify(state.collaborationEvolution??null)===JSON.stringify(this.collaborationEvolution),
      'collaboration version and mode are pinned for the lifetime of a task');
    if(this.collaborationEvolution)this.state.collaboration??={next_exposure:1,next_handoff:1,exposures:{},handoffs:[],actions:[]};
    const evolutionConfig=validateContextEvolution(contextEvolution);
    check(!evolutionConfig||(structuredContext&&adaptiveRecovery),'context evolution requires structured context and adaptive recovery');
    this.contextEvolution=evolutionConfig?new ContextEvolution(taskId,evolutionConfig,this.state.contextEvolution??null):null;
    check(routeExecution||!this.state.routeExecution,'cannot disable route execution on a checkpoint containing protocol state');
    this.routeExecution=routeExecution?new RouteExecution(taskId,this.state.routeExecution??null):null;
    check(hldControls||!this.state.guiControls,'cannot disable GUI controls on a protocol checkpoint');
    check(!hldControls||adaptiveRecovery,'GUI controls require adaptive recovery');
    this.controls=hldControls?new GUIControls(taskId,this.state.guiControls??null):null;
    // Discard retired annotation state when reading a compatible old checkpoint.
    delete this.state.visualWarnings;
    this.planner = new GUIPlanner(configuration({semanticPlannerEnabled:true, semanticReconnaissanceSteps:1,
      semanticRouteWindow:routeWindow, semanticPlannerCooldown:2, semanticMaxRoutes:6}), this.state.planner);
    this.planner.config.routeExecutionEnabled=!!this.routeExecution;
    if(this.routeExecution) {
      this.planner.state.legacySelectionSwitches??=this.state.routeExecution?0:this.planner.state.switches;
      this.planner.state.switches=this.routeExecution.state.counts.implemented;
      this.planner.state.implementedSwitches=this.routeExecution.state.counts.implemented;
    }
    if (!state) { this.planner.state.phase = 'planning'; this.planner.queue('initial'); }
    this.visual = new VisualEvidence(taskId);
    restoreWorkflowExecution(this);
    restoreMainWorkflow(this);
  }
  workflowStart(value) {return workflowStart(this,value);}
  workflowNext(value) {return workflowNext(this,value);}
  workflowRecord(value) {return workflowRecord(this,value);}
  mainStart(value) {return mainStart(this,value);}
  mainNext(value) {return mainNext(this,value);}
  stageContract(value) {
    const p=this.state.mainWorkflowExecution?.pending;
    check(p?.type==='role'&&p.role==='planner'&&p.stage==='contract'&&!this.state.contractReady,'contract draft outside Graph operation');
    check(value&&Array.isArray(value.obligations)&&value.obligations.length>0,'contract draft requires obligations');
    this.state.pendingContract={value:clone(value),frame:this.state.current};
    this.event('contract_proposed',{frame:this.state.current});return {staged:true};
  }
  mainRecord(value) {return mainRecord(this,value);}
  // Screenshots are restored separately from an immutable on-disk frame archive.
  restoreFrames(rows) {
    for (const f of rows) this.visual.addFrame({...f,taskId:this.taskId,bytes:Buffer.from(f.base64,'base64')});
    for (const t of this.state.transitions) this.visual.addTransition({...t,taskId:this.taskId});
    for (const m of this.memory.state.items) {
      const ids = m.evidence_ids.filter(id => this.state.transitions.some(t => t.id === id));
      if(ids.length) this.visual.attachMemory({taskId:this.taskId,memory:this.memory,memoryId:m.id,transitionIds:ids});
    }
  }
  event(type, data = {}) { this.state.events.push({type,step:this.state.step,...clone(data)}); }
  snapshot() { return clone({...this.state,memory:this.memory.state,planner:this.planner.state,
    semanticTrace:this.semantic.state,verification:this.verification.state,
    ...(this.routeExecution?{routeExecution:this.routeExecution.snapshot()}:{}),
    ...(this.controls?{guiControls:this.controls.snapshot()}:{}),
    ...(this.guiContext?{guiContext:this.guiContext.snapshot()}:{} ),
    ...(this.contextEvolution?{contextEvolution:this.contextEvolution.snapshot()}:{} ),
    ...(this.harnessEvolution?{harnessEvolution:clone(this.harnessEvolution)}:{}),
    ...(this.collaborationEvolution?{collaborationEvolution:clone(this.collaborationEvolution)}:{})}); }
  collaborationQuery() {
    const semantic=this.semantic.state.current;
    // Once a route/current semantic surface exists, the broad task text must not
    // keep unrelated advice alive after the team has moved to another surface.
    const active=this.planner.active();
    const semanticQuery=semantic?.frame_id===this.state.current?[semantic.app,semantic.surface,...semantic.visible_facts].join(' '):'';
    const routeQuery=[active?.hypothesis,active?.mechanism,active?.target].filter(Boolean).join(' ');
    const parts=[routeQuery.slice(0,2000),semanticQuery.slice(0,2000)];
    if(!parts.some(Boolean))parts.push(this.instruction.slice(0,2000));
    const events=this.state.events;
    const switchedAfter=(step,index=-1)=>events.some((event,i)=>
      ['semantic_route_selected','semantic_route_switch_proposed'].includes(event.type)&&event.from!==event.to&&
      (event.step>step||event.step===step&&(index<0||i>index)));
    // activeRoleErrors contains unresolved failures; the roleErrors archive does
    // not. A new observation can supersede an error before its role runs again,
    // so only use errors at this observation boundary, with no later route switch.
    for(const [role,error] of Object.entries(this.state.activeRoleErrors??{}).slice(0,5)) {
      if(error?.step!==this.state.step||typeof error.reason!=='string')continue;
      if(error.frame_id!==undefined&&error.frame_id!==this.state.current)continue;
      if(error.route_id!==undefined&&error.route_id!==this.planner.state.active)continue;
      const index=events.findLastIndex(event=>event.type==='role_unavailable'&&event.role===role&&event.step===error.step&&event.reason===error.reason);
      if(switchedAfter(error.step,index))continue;
      if(events.some((event,i)=>event.type==='role_applied'&&event.role===role&&
        (event.step>error.step||event.step===error.step&&(index<0||i>index))))continue;
      parts.push(`${role} unavailable: ${error.reason.slice(0,400)}`);
      if(role==='planner'&&active)parts.push('Planner unavailable; fallback retains the current route without reselection.');
    }
    const pending=this.semantic.pending(this.state.transitions).filter(row=>
      this.state.evidence[row.id]?.semanticRoute===this.planner.state.active);
    // Ordinary batching is not a converter failure. Use actual pending action
    // descriptions, never protocol labels manufactured from the pending flag.
    for(const row of pending.slice(-3))if(typeof row.action?.description==='string')parts.push(row.action.description.slice(0,400));
    for(const item of (this.state.recoveryItems??[]).filter(row=>row.status==='pending').slice(-3)) {
      const evidence=this.state.evidence[item.evidence_id];
      if(!evidence||evidence.semanticRoute!==this.planner.state.active||switchedAfter(item.step))continue;
      parts.push([item.reason,item.next_step].filter(value=>typeof value==='string').map(value=>value.slice(0,400)).join(' '));
    }
    // Native feedback must still describe the current observation. Collaboration
    // advice is deliberately excluded so an experience cannot keep itself alive.
    const feedback=this.state.feedback.at(-1),latestId=this.state.recent.at(-1);
    if(feedback?.role==='monitor'&&feedback.step===this.state.step&&
      ['pending','uncertain','ineffective'].includes(feedback.latest_action?.outcome)&&
      feedback.latest_action.evidence_id===latestId&&this.state.evidence[latestId]?.semanticRoute===this.planner.state.active)
      parts.push([feedback.reason,feedback.latest_action.reason,feedback.latest_action.next_step]
        .filter(value=>typeof value==='string').map(value=>value.slice(0,400)).join(' '));
    const verification=this.verification.state;
    if(verification.phase==='verifying'&&!switchedAfter(verification.step))
      for(const row of verification.checks.filter(row=>row.status==='pending'&&
        (verification.frame===this.state.current||row.evidence_ids.includes(latestId)&&
          this.state.evidence[latestId]?.semanticRoute===this.planner.state.active)).slice(0,3))
        parts.push([row.instruction,row.expected].filter(value=>typeof value==='string').map(value=>value.slice(0,400)).join(' '));
    return parts.filter(Boolean).join(' ').slice(0,10000);
  }
  collaborationContext(role,payload,system) {
    const config=this.collaborationEvolution;
    if(!config||!['planner','solver','monitor'].includes(role))return {payload,system};
    const query=this.collaborationQuery();
    const candidates=retrieveExperiences(config,query);
    const state=this.state.collaboration;
    const selected=[],handoffs=[];
    // Whole-record packing bounds extra context independently of native history.
    // A long condition is never silently clipped into an unconditional command.
    const view=()=>({version_id:config.version_id,exposure_id:'CX9999999999999999',
      experiences:selected.map(e=>({id:e.id,condition:e.condition,avoid_when:e.avoid_when,lesson:e.lesson,instruction:e.roles[role]})),incoming_handoffs:handoffs});
    for(const row of candidates) {selected.push(row);if(JSON.stringify(view()).length>6000)selected.pop();}
    const ids=selected.map(e=>e.id),latestHandoffs=new Map();
    for(const h of state.handoffs)if(ids.includes(h.experience_id)&&h.role!==role)
      latestHandoffs.set(`${h.experience_id}:${h.role}`,h);
    const nativeHandoffs=[...latestHandoffs.values()].filter(h=>h.decision!=='skip').slice(-6);
    const handoffPolicy=this.executionPolicy('handoff',role,nativeHandoffs,{query,stage:payload.stage});
    const relevantHandoffs=config.mode==='enforce'&&handoffPolicy?handoffPolicy.records:nativeHandoffs;
    const packHandoffs=rows=>{
      handoffs.length=0;
      for(const h of [...rows].reverse()) {
        handoffs.unshift({...clone(h),status:h.route_id!==this.planner.state.active?'different_route':h.frame_id!==this.state.current?'requires_recheck':'current_claim',verified:false});
        if(JSON.stringify(view()).length>6000)handoffs.shift();
      }
    };
    if(config.mode==='enforce'&&handoffPolicy) {
      packHandoffs(nativeHandoffs);
      const mandatory=new Set(handoffs.filter(h=>h.frame_id===this.state.current||h.decision==='recheck'||h.disputed).map(h=>h.handoff_id));
      // Learned ranking cannot push baseline-visible current or unresolved
      // handoffs out of the existing whole-record budget.
      packHandoffs([...relevantHandoffs.filter(h=>!mandatory.has(h.handoff_id)),...relevantHandoffs.filter(h=>mandatory.has(h.handoff_id))]);
      const chosen=new Map(handoffs.map(h=>[h.handoff_id,h]));
      handoffs.splice(0,handoffs.length,...relevantHandoffs.filter(h=>chosen.has(h.handoff_id)).map(h=>chosen.get(h.handoff_id)));
    } else {
      packHandoffs(relevantHandoffs);
    }
    const record={role,version_id:config.version_id,mode:config.mode,frame_id:this.state.current,retrieval_query:query,
      route_id:this.planner.state.active,experience_ids:ids,handoff_ids:handoffs.map(h=>h.handoff_id),handoff_revision:state.next_handoff,delivered:config.mode==='enforce'&&ids.length>0,
      omitted_experience_ids:candidates.filter(e=>!ids.includes(e.id)).map(e=>e.id),
      omitted_handoff_ids:relevantHandoffs.filter(h=>!handoffs.some(row=>row.handoff_id===h.handoff_id)).map(h=>h.handoff_id),
      extra_context_chars:JSON.stringify(view()).length,extra_context_limit:6000};
    const old=state.exposures[role];
    const equal=old&&JSON.stringify({...old,exposure_id:undefined,step:undefined})===JSON.stringify(record);
    const exposure=equal?old:{...record,exposure_id:`CX${state.next_exposure++}`,step:this.state.step};
    state.exposures[role]=exposure;
    if(!equal)this.event('collaboration_exposure',exposure);
    if(config.mode==='enforce')this.state.supplied[role].collaboration_exposure_id=exposure.exposure_id;
    if(!exposure.delivered)return {payload,system};
    payload.collaboration={version_id:config.version_id,exposure_id:exposure.exposure_id,
      experiences:selected.map(e=>({id:e.id,condition:e.condition,avoid_when:e.avoid_when,lesson:e.lesson,instruction:e.roles[role]})),
      incoming_handoffs:handoffs};
    system+='\n'+COLLABORATION_RULES;
    if(['planner','monitor'].includes(role))system+='\n'+COLLABORATION_REVIEW_RULES;
    return {payload,system};
  }
  executionPolicy(target,role,records,options={}) {
    const config=this.collaborationEvolution;
    if(!config?.execution_policy)return null;
    const result=applyRuntimePolicy(config.execution_policy,{target,records,
      context:runtimePolicyContext(this,role,options.stage??null),current_frame:this.state.current,
      route_id:this.planner.state.active,evidence:this.state.evidence,step:this.state.step,...options});
    this.event('execution_policy_decision',{version_id:config.version_id,mode:config.mode,role,
      frame_id:this.state.current,route_id:this.planner.state.active,...result.decision,
      enforced:config.mode==='enforce',causal_benefit_proven:false});
    return result;
  }
  collaborationAccepted(role,answer,stage,reviews) {
    const config=this.collaborationEvolution;
    if(!config)return;
    this.event('collaboration_role_accepted',{role,stage,frame_id:this.state.current,
      route_id:this.planner.state.active,version_id:config.version_id,answer:clone(answer)});
    const state=this.state.collaboration;
    for(const review of reviews) {
      const row={...clone(review),handoff_id:`CH${state.next_handoff++}`,role,frame_id:this.state.current,
        route_id:this.planner.state.active,exposure_id:state.exposures[role].exposure_id,version_id:config.version_id,
        ...(config.execution_policy?{step:this.state.step}:{})};
      state.handoffs.push(row);this.event('collaboration_handoff',row);
    }
    state.handoffs=state.handoffs.slice(-96);
    if(role!=='monitor')return;
    const latest=answer.latest_action,id=latest?.evidence_id,evidence=this.state.evidence[id];
    const action=state.actions.find(a=>a.evidence_id===id);
    if(!action||action.monitor_outcome||id!==this.state.recent.at(-1)||!evidence?.executed||!evidence.complete)return;
    action.monitor_outcome=latest.outcome;
    const eligible=['effective','ineffective'].includes(latest.outcome)&&['success','unknown'].includes(evidence.receipt_status);
    this.event('collaboration_outcome',{version_id:config.version_id,call_id:action.call_id,evidence_id:id,
      experience_ids:action.experience_ids,handoff_ids:action.handoff_ids,outcome:latest.outcome,
      receipt_status:evidence.receipt_status,eligible_feedback:eligible,causal_benefit_proven:false});
  }
  flushRouteExecution() {
    if(!this.routeExecution)return;
    this.planner.state.implementedSwitches=this.routeExecution.state.counts.implemented;
    this.planner.state.switches=this.routeExecution.state.counts.implemented;
    const request=this.routeExecution.replan();
    if(request)this.planner.queue(request.kind,request.evidence_ids);
    for(const e of this.routeExecution.drain()){const {type,...data}=e;this.event(type,data);}
  }
  flushControls() {
    if(!this.controls)return;
    for(const e of this.controls.drain()) {
      const {type,...data}=e;this.event(type,data);
      if(type==='gui_memory_disputed')this.planner.queue('memory_contradiction',data.evidence_ids);
    }
    if(this.controls.needsPlan()) {
      const prior=this.planner.state.pending;
      if(prior?.kind!=='control_rejection_stall')this.planner.state.pending=null;
      this.planner.queue('control_rejection_stall',this.controls.clock.state.controls.slice(-3).map(r=>r.id));
      if(prior&&prior.kind!=='control_rejection_stall')this.planner.state.pending.interrupted_trigger=clone(prior);
    }
  }
  control(request) {
    check(this.controls&&!this.state.halted,'GUI controls unavailable');
    if(request.action==='reject') {
      const row=this.controls.rejected(String(request.reason),request.proposal??{},request.kind??'solver_protocol');
      this.flushControls();return row;
    }
    const supplied=this.state.supplied.solver;
    check(supplied?.frame_id===this.state.current,'fresh Solver context required');
    const draft=new GUIControls(this.taskId,this.controls.snapshot());
    let result;
    if(request.action==='history')result=draft.history(request.request,this);
    else if(request.action==='update'){draft.update(request.value,this,supplied,'solver');result={accepted:true};}
    else throw new Error('unknown GUI control operation');
    this.controls=draft;this.flushControls();return result;
  }
  observe({base64, metrics = null, receipt = {status:'unknown',publicMessage:'No execution receipt supplied'}, keyframes=[]}) {
    check(!this.state.halted, 'task already halted');
    // Reject corrupt input before mutating the step, pending action or archive.
    const preview=new VisualEvidence(this.taskId),next=this.state.step+1;
    check(Array.isArray(keyframes)&&['success','failure','unknown'].includes(receipt.status),'invalid observation receipt or keyframes');
    preview.addFrame({taskId:this.taskId,id:`F${next}`,step:next,phase:'observation',bytes:Buffer.from(base64,'base64'),mime:'image/png'});
    for(const [index,k] of keyframes.entries()) {
      check(txt(k.base64)&&Number.isFinite(k.offset_seconds)&&k.offset_seconds>=0,'invalid transient sample');
      const f=preview.addFrame({taskId:this.taskId,id:`T${next}_${index}`,step:next,phase:'observation',bytes:Buffer.from(k.base64,'base64'),mime:'image/png'});
      check(f.sha256===k.source_sha256,'transient screenshot hash mismatch');
    }
    const step = ++this.state.step, id = `F${step}`;
    const bytes = Buffer.from(base64,'base64');
    const frame = this.visual.addFrame({taskId:this.taskId,id,step,phase:'observation',bytes,mime:'image/png'});
    const measured=metrics&&/^[a-f0-9]{64}$/.test(metrics.pixel_sha256)?{
      pixel_sha256:metrics.pixel_sha256,
      mean_absolute_difference:Number.isFinite(metrics.mean_absolute_difference)?metrics.mean_absolute_difference:null,
      changed_pixel_fraction:Number.isFinite(metrics.changed_pixel_fraction)?metrics.changed_pixel_fraction:null}:null;
    frame.pixel_sha256=measured?.pixel_sha256??frame.sha256;
    this.state.frames.push(frame);
    const pending = this.state.pendingAction;
    this.state.current = id;
    if(pending) {
      check(['success','failure','unknown'].includes(receipt.status), 'invalid receipt');
      const eid=`E${step}`;
      const transition=this.visual.addTransition({taskId:this.taskId,id:eid,before:pending.frame,after:id,
        action:pending.action,receipt});
      this.state.transitions.push(transition);
      const prior=this.state.frames.find(f=>f.id===pending.frame);
      // 'unknown:visual' deliberately prevents CLI workspace-fingerprint applicability.
      const row={id:eid,complete:true,executed:true,tool:'gui',callId:pending.callId,key:pending.key,
        before:'unknown:visual',after:'unknown:visual',stdout:transition.receipt.publicMessage,stderr:'',
        semanticRoute:pending.route,frame_ids:[pending.frame,id],action:pending.action,
        receipt_status:receipt.status,route_attempt_id:pending.route_attempt_id??null,
        image_identity_equal:prior.sha256===frame.sha256,visual_metrics:measured,task_progress:'unassessed'};
      if(this.reliableEvidence) {
        const previous=this.state.transitions.at(-2);
        if(pending.action.read_only===true&&pending.action.inspection!==true)
          row.observation_origin=previous?.action.inspection===true?previous.id:this.state.evidence[previous?.id]?.observation_origin??null;
        if(pending.action.read_only!==true)this.state.lastPotentialWriteStep=step;
      }
      this.state.evidence[eid]=row;
      if(this.collaborationEvolution) {
        const linked=this.state.collaboration.actions.find(a=>a.call_id===pending.callId);
        if(linked) {
          linked.evidence_id=eid;linked.receipt_status=receipt.status;
          this.event('collaboration_observation',{version_id:this.collaborationEvolution.version_id,
            call_id:pending.callId,evidence_id:eid,receipt_status:receipt.status});
        }
      }
      this.controls?.observed(this,row);this.flushControls();
      if(this.adaptiveRecovery&&pending.memory_use?.length) {
        const outcome={evidence_id:eid,action_key:pending.key,memory_use:pending.memory_use,
          receipt:clone(receipt),visual_metrics:measured,semantic_result:'awaiting_monitor',causal_benefit_proven:false};
        this.state.memoryOutcomes.push(outcome);this.event('memory_action_outcome',outcome);
      }
      if(this.activeVerification&&(pending.verification_check_id||this.reliableEvidence&&this.verification.state.phase==='verifying'&&validObservation(this.state,eid))) {
        this.verification.observe(pending.verification_check_id??this.verification.active()?.id,{id:eid,step,receipt:transition.receipt});
        this.event('verification_observation',{check_id:pending.verification_check_id,evidence_id:eid});
      }
      this.planner.observe(row);
      this.routeExecution?.observe(row,pending.route_attempt_id,step);
      this.flushRouteExecution();
      this.state.recent.push(eid); this.state.recent=this.state.recent.slice(-16);
      this.state.pendingAction=null;
      this.state.review=null; // Every executed action invalidates visual completion claims.
      this.event('transition',{evidence_id:eid,receipt:transition.receipt,route:pending.route});
      const tail=this.state.recent.slice(-3).map(id=>this.state.evidence[id]);
      if(tail.length===3 && tail.every(r=>r.semanticRoute===pending.route && r.image_identity_equal && r.key===tail[0].key)) {
        this.planner.queue('repeated_visual_action',tail.map(r=>r.id));
        this.event('loop_candidate',{kind:'same_action_same_pixels',evidence_ids:tail.map(r=>r.id),semantic_proof:false});
      }
      const cycle=this.state.recent.slice(-4).map(id=>this.state.evidence[id]);
      const hashes=cycle.length===4?[cycle[0].frame_ids[0],...cycle.map(r=>r.frame_ids[1])]
        .map(id=>this.state.frames.find(f=>f.id===id).pixel_sha256):[];
      if(hashes.length===5&&cycle.every(r=>r.semanticRoute===pending.route)&&hashes[0]!==hashes[1]&&
          hashes[0]===hashes[2]&&hashes[2]===hashes[4]&&hashes[1]===hashes[3]) {
        this.state.loopCandidate={kind:'page_oscillation_ABABA',evidence_ids:cycle.map(r=>r.id),step};
        this.event('loop_candidate',{...this.state.loopCandidate,semantic_proof:false});
      } else if(tail.length===3&&tail.every(r=>r.semanticRoute===pending.route&&r.visual_metrics?.mean_absolute_difference!==null&&
          r.visual_metrics?.mean_absolute_difference<0.004&&r.visual_metrics?.changed_pixel_fraction<0.02)) {
        this.state.loopCandidate={kind:'low_visual_change',evidence_ids:tail.map(r=>r.id),step};
        this.event('loop_candidate',{...this.state.loopCandidate,semantic_proof:false});
      }
      const active=this.planner.active();
      if(active && active.executions-active.reviewed_at>=this.planner.config.semanticRouteWindow) {
        const last=this.state.feedback.at(-1);
        if(this.adaptiveRecovery&&last?.role==='monitor'&&last.verdict==='progress'&&
            last.latest_action?.outcome==='effective'&&safelyRecent(last.step,step,this.monitorEvery)&&
            !this.state.recoveryItems.some(r=>r.status==='pending')) {
          active.reviewed_at=active.executions;
          this.event('productive_route_continued',{route:active.id,evidence_ids:last.evidence_ids,source:'recent_monitor'});
        } else this.planner.queue('route_window',this.state.recent.slice(-4));
      }
    }
    // Historical samples are bound to the actual pending action's observation, never new actions.
    for(const [index,k] of keyframes.entries()) {
      check(txt(k.base64)&&Number.isFinite(k.offset_seconds)&&k.offset_seconds>=0,'invalid transient sample');
      const kid=`T${step}_${index}`,raw=Buffer.from(k.base64,'base64');
      const f=this.visual.addFrame({taskId:this.taskId,id:kid,step,phase:'observation',bytes:raw,mime:'image/png'});
      check(f.sha256===k.source_sha256,'transient screenshot hash mismatch');
      const record={...f,evidence_id:pending?`E${step}`:null,offset_seconds:k.offset_seconds,
        ocr_text:String(k.ocr_text??'').slice(0,12000),historical:true};
      this.state.frames.push(f);this.state.transientFrames.push(record);
    }
    this.event('observation',{frame_id:id,sha256:frame.sha256,keyframes:keyframes.length});
    if(this.controls&&!pending)this.controls.observed(this,null);
    return this.schedule();
  }
  schedule() {
    const s=this.state;
    const result={step:s.step,contract:!s.contractReady,monitor:s.recent.length>0 && (s.step-s.lastMonitor>=this.monitorEvery||
      s.loopCandidate?.step===s.step&&s.lastMonitor!==s.step),
      plan:!!this.planner.state.pending && (s.lastPlan<0 || s.step-s.lastPlan>=2),
      trigger:this.planner.state.pending?.kind??null,halted:s.halted};
    if(this.activeVerification&&['verifying','review_ready'].includes(this.verification.state.phase))result.plan=false;
    if(this.hldCritic&&['review_unavailable','needs_revision'].includes(this.verification.state.phase)&&this.planner.state.pending)result.plan=true;
    // Review actual execution before a periodic plan can erase the attempt.
    if(this.routeExecution?.pending())result.plan=false;
    if(this.routeExecution?.needsReview())result.monitor=true;
    if(this.routeExecution?.active()?.replan_requested&&this.planner.state.pending&&s.lastPlan!==s.step)
      result.plan=true;
    if(this.controls?.needsPlan())result.plan=true;
    if(this.controls?.state.activeExperiment?.evidence_ids.length&&s.lastMonitor!==s.step)result.monitor=true;
    // Flush a full batch even with sparse Monitor/Planner schedules. This bounds
    // unconverted history to three actions while conversion is available.
    result.converter=!!s.current&&!s.halted&&s.lastConverterAttemptFrame!==s.current&&
      (result.contract||result.plan||(!this.adaptiveRecovery&&result.monitor)||this.semantic.pending(s.transitions).length>=4);
    return result;
  }
  semanticView(evidenceIds=[],retrievedSegments=[]) {
    const pending=this.semantic.pending(this.state.transitions);
    if(!this.taskMemoryEnabled)return currentSemantic({...this.semantic.view(this.state.current,[]),
      pending_count:pending.length,pending_evidence_ids:pending.slice(0,8).map(t=>t.id),history_complete:pending.length===0},this.state.current);
    return {...this.semantic.view(this.state.current,evidenceIds),pending_count:pending.length,
      pending_evidence_ids:pending.slice(0,8).map(t=>t.id),
      history_complete:pending.length===0,retrieved_segments:clone(retrievedSegments),
      retrieval_method:'bounded_lexical_overlap; historical interpretations require rechecking'};
  }
  converterContext() {
    // Keep every unconverted transition in the archive. Process oldest first without
    // silently dropping a backlog after a failed conversion; at most four per request.
    const pending=this.semantic.pending(this.state.transitions), batch=pending.slice(0,4);
    const visual=this.visual.forRole({taskId:this.taskId,role:'converter',currentFrameId:this.state.current,
      transitionIds:batch.map(t=>t.id)});
    const evidence=Object.fromEntries(batch.map(t=>[t.id,this.state.evidence[t.id]]));
    this.state.supplied.converter={frame_id:this.state.current,frame_ids:visual.frames.map(f=>f.id),
      evidence_ids:batch.map(t=>t.id),memory_ids:[]};
    return {system:this.taskMemoryEnabled?PROMPTS.converter:localOnlyPrompt(PROMPTS.converter,'converter'),images:visual.frames,payload:{task_id:this.taskId,
      ...(!this.taskMemoryEnabled?{task_memory_enabled:false,local_experience_policy:'current_context_only_v1'}:{}),
      original_task:this.instruction,frame_id:this.state.current,evidence,
      semantic_trace:this.semanticView(),batch:{size:batch.length,remaining:pending.length-batch.length},
      previous_error:this.state.activeRoleErrors.converter??null,
      visual:{...visual,frames:visual.frames.map(({dataUrl,...f})=>f)}}};
  }
  context(role, stage = null) {
    check(['converter','planner','solver','monitor','critic'].includes(role),'unknown role');
    check(this.state.current,'observation required');
    if(role==='converter')return this.converterContext();
    const route=this.planner.view();
    const currentSemantic=this.semantic.state.current;
    const semanticQuery=currentSemantic?.frame_id===this.state.current?
      [currentSemantic.app,currentSemantic.surface,...currentSemantic.visible_facts].join(' '):'';
    const query=[this.instruction,route.active_route?.hypothesis,route.active_route?.mechanism,
      semanticQuery,
      ...this.state.recent.slice(-2).map(id=>this.state.evidence[id].action.description??'')].join(' ');
    const managed=this.structuredContext&&['solver','planner'].includes(role)&&stage!=='contract';
    const recalled=this.memory.recall(query,'unknown:visual',{},4,
      [...(managed?(route.active_route?.memory_use??[]).map(m=>m.id):[]),
        ...(this.controls&&/^M\d+$/.test(this.controls.state.history?.request?.id??'')?[this.controls.state.history.request.id]:[])])
      .map(m=>this.controls?this.controls.memoryView(m,this):m);
    const harnessQuery=[route.active_route?.hypothesis,route.active_route?.mechanism,semanticQuery].filter(Boolean).join(' ')||query;
    const harnessPins=[...(route.active_route?.memory_use??[]).map(m=>m.id),
      ...(this.controls&&/^M\d+$/.test(this.controls.state.history?.request?.id??'')?[this.controls.state.history.request.id]:[])];
    const baselineSelection=managed?reserveMemories(recalled,this.contextBudget.memoryChars):null;
    const harnessMemories=managed&&this.harnessEvolution?
      rankHarnessMemories(recalled,this.harnessEvolution.policy,harnessQuery,harnessPins):null;
    const candidateSelection=harnessMemories?reserveMemories(harnessMemories,this.contextBudget.memoryChars):null;
    const memoryPolicy=managed?this.executionPolicy('memory',role,recalled,{query:harnessQuery,pinned_ids:harnessPins,stage}):null;
    let executionSelection=memoryPolicy?reserveMemories(memoryPolicy.records,this.contextBudget.memoryChars):null;
    if(memoryPolicy?.protected_ids.length) {
      // Preserve baseline-visible current, disputed and route-bound records even
      // when a reordered longer record would otherwise consume their reserve.
      const mandatory=new Set(baselineSelection.shown.filter(m=>memoryPolicy.protected_ids.includes(m.id)).map(m=>m.id));
      const fixed=memoryPolicy.records.filter(m=>mandatory.has(m.id));
      const used=reserveMemories(fixed,Number.MAX_SAFE_INTEGER).usedChars;
      const free=reserveMemories(memoryPolicy.records.filter(m=>!mandatory.has(m.id)),Math.max(2,this.contextBudget.memoryChars-used+2));
      const keep=new Set([...mandatory,...free.shown.map(m=>m.id)]);
      executionSelection=reserveMemories(memoryPolicy.records.filter(m=>keep.has(m.id)),Number.MAX_SAFE_INTEGER);
      executionSelection.reservedChars=this.contextBudget.memoryChars;
      executionSelection.omitted=memoryPolicy.records.filter(m=>!keep.has(m.id)).map(m=>m.id);
    }
    const policyEnforced=this.collaborationEvolution?.mode==='enforce'&&!!this.collaborationEvolution.execution_policy;
    const selection=policyEnforced&&executionSelection?executionSelection:
      candidateSelection&&this.harnessEvolution.mode==='enforce'?candidateSelection:baselineSelection;
    const memory=selection?selection.shown:recalled;
    // Text retrieval brings old interface episodes back even when Monitor did not
    // admit them into TaskMemory. Supply one raw transition per retrieved segment
    // to keep image recall bounded; other segment references remain archival.
    const semanticRecall=this.taskMemoryEnabled&&role!=='critic'&&semanticQuery?this.semantic.recall(semanticQuery,2):{segments:[]};
    const recalledTransitions=[...semanticRecall.segments.map(s=>s.evidence_ids.at(-1)),
      ...(this.taskMemoryEnabled&&managed&&semanticRecall.segments.length===0?this.guiContext.recallTransitions(this,query):[])];
    const verificationRefs=this.activeVerification&&role==='critic'&&['check','review','verdict'].includes(stage)?
      this.verification.state.checks.flatMap(c=>c.evidence_ids.slice(-1)):[];
    const evidenceFrames=this.reliableEvidence&&role==='critic'?selectedEvidence(this.state,this.semantic.state):[];
    const pinnedTransitions=evidenceFrames.flatMap(fid=>this.state.transitions.filter(t=>t.after===fid||this.state.transientFrames.some(f=>f.id===fid&&f.evidence_id===t.id)).map(t=>t.id));
    const executionRefs=this.routeExecution&&['planner','solver','monitor'].includes(role)?this.routeExecution.references():[];
    const transitions=[...new Set([...this.state.recent.slice(this.state.loopCandidate?.step===this.state.step?-4:-3),
      ...recalledTransitions,...verificationRefs,...pinnedTransitions,...executionRefs,
      ...(stage==='contract'?[]:[...workflowEvidence(this,role),...mainWorkflowEvidence(this,role)]),
      ...(this.controls&&role!=='critic'?this.controls.references():[])])];
    const keyframes=role==='critic'?retrieveTransient(this.state.transientFrames,
      [this.instruction,...this.state.obligations.map(o=>o.predicate+' '+(o.evidence_requirement??''))].join(' '),transitions):[];
    for(const k of keyframes)if(k.evidence_id&&!transitions.includes(k.evidence_id))transitions.push(k.evidence_id);
    // Limit original image recall to two memory records, retaining textual recall of four.
    const visual=this.visual.forRole({taskId:this.taskId,role,currentFrameId:this.state.current,
      memory:this.memory,recalledMemoryIds:role==='critic'&&(stage==='audit'||this.activeVerification)?[]:(baselineSelection?.shown??memory).slice(0,2).map(m=>m.id),transitionIds:transitions,
      extraFrameIds:[...(role==='critic'&&['audit','verdict'].includes(stage)?['F0']:[]),...keyframes.map(k=>k.id),...evidenceFrames,
        ...(this.controls&&role!=='critic'?this.controls.state.history?.frame_ids??[]:[])]});
    const evidenceIds=visual.transitions.map(t=>t.id);
    // Preserve the baseline screenshot selection. Newly visible conditional records
    // retain real archived source rows; historical text still requires rechecking.
    if(managed&&(this.harnessEvolution?.mode==='enforce'||policyEnforced))for(const m of memory.filter(m=>!baselineSelection.shown.some(original=>original.id===m.id)))
      for(const id of m.evidence_ids??[])if(this.state.evidence[id]&&!evidenceIds.includes(id))evidenceIds.push(id);
    const evidence=Object.fromEntries(evidenceIds.map(id=>[id,this.state.evidence[id]]));
    let payload={task_id:this.taskId,original_task:this.instruction,stage,frame_id:this.state.current,
      evidence,memory,planner:route,retained_routes:clone(this.planner.state.routes),
      next_route_id:`D${this.planner.state.nextRouteId}`,diagnosis:this.state.diagnosis,
      obligations:this.state.obligations,review:this.state.review,feedback:this.state.feedback.slice(-4),
      completion_audit:this.state.completionAudit??null,
      loop_candidate:this.state.loopCandidate?.step===this.state.step?this.state.loopCandidate:null,
      previous_error:this.state.activeRoleErrors[role]??null,
      visual:{...visual,frames:visual.frames.map(({dataUrl,...f})=>f)}};
    if(this.routeExecution&&['planner','solver','monitor'].includes(role)) {
      payload.route_execution=this.routeExecution.view();
      payload.route_execution_review_required=role==='monitor'&&this.routeExecution.needsReview();
    }
    if(this.controls&&['planner','solver','monitor'].includes(role)) {
      payload.hld_controls=this.controls.view(this);
      payload.control_events=this.controls.clock.evidence();
    }
    if(this.adaptiveRecovery) {
      payload.recovery_items=clone(this.state.recoveryItems.filter(r=>r.status==='pending').slice(-3));
      payload.adaptive_recovery=true;
      payload.latest_transition_id=this.state.recent.at(-1)??null;
    }
    if(this.activeVerification&&!(role==='critic'&&stage==='audit'))payload.verification=this.verification.view();
    if(this.routeFeedbackEnabled&&!(role==='critic'&&stage==='audit')) {
      payload.route_feedback_required=role==='planner'&&!!this.planner.active()&&evidenceIds.length>0&&
        (!this.controls||this.state.evidence[this.state.recent.at(-1)]?.semanticRoute===this.planner.state.active);
      payload.goal_issues=clone(this.state.goalIssues);
      payload.recent_route_feedback=clone(this.state.routeFeedback.slice(-3));
    }
    if(role==='critic'&&stage==='verify')payload.candidate_observation_risks={
      attribution:'Converter interpretations requiring raw-image checking',
      frame_id:currentSemantic?.frame_id,unknowns:currentSemantic?.unknowns??[]};
    if(role==='critic'&&['verify','check','review'].includes(stage))payload.proposed_completion=this.state.completionCandidate??null;
    if(this.hldCritic)payload.critic_control={blocked:!!this.state.criticControl.blocked[reviewKey(this.state)],
      reason:this.state.criticControl.blocked[reviewKey(this.state)]??null,
      rule:'Unchanged evidence cannot restart a failed review. Preserve completed work; choose a useful task observation or report the blocker.'};
    if(this.activeVerification&&role==='critic')for(const key of ['planner','retained_routes','diagnosis','memory'])delete payload[key];
    if(role!=='critic')payload.semantic_trace=this.semanticView(evidenceIds,semanticRecall.segments);
    if(role==='planner'&&stage!=='contract') {
      const pending=this.semantic.pending(this.state.transitions).map(t=>t.id);
      payload.semantic_readiness={current_frame:this.state.current,converted_frame:this.semantic.state.current?.frame_id??null,
        pending_count:pending.length,missing_trigger_evidence_ids:(this.planner.state.pending?.evidence_ids??[]).filter(id=>pending.includes(id)),
        complete:this.semantic.state.current?.frame_id===this.state.current&&pending.length===0,
        fallback:'If incomplete, inspect supplied original screenshots and native actions; do not treat missing text as observed facts.'};
      this.event('planner_semantic_readiness',payload.semantic_readiness);
    }
    if(role==='planner')payload.diagnosis_required=!!this.planner.state.pending&&
      !['initial','route_window'].includes(this.planner.state.pending.kind);
    this.state.supplied[role]={frame_id:this.state.current,frame_ids:visual.frames.map(f=>f.id),
      evidence_ids:evidenceIds,memory_ids:memory.map(m=>m.id),answer_revision:this.state.answerRevision??0,diagnosis_required:payload.diagnosis_required??false,
      route_attempt_id:this.routeExecution?.active()?.id??null,
      control_ids:this.controls&&role==='planner'?Object.keys(this.controls.clock.evidence()):[],
      control_revision:this.controls?.clock.state.steps??0,
      route_review_required:payload.route_execution_review_required??false};
    if(role==='critic'&&stage==='audit') {
      for(const key of ['obligations','review','planner','retained_routes','diagnosis','memory','previous_error','completion_audit','feedback','loop_candidate'])delete payload[key];
      payload.evidence=Object.fromEntries(visual.transitions.map(t=>[t.id,{id:t.id,before:t.before,after:t.after,action:t.action,receipt:t.receipt}]));
    }
    let system=role==='solver'?SOLVER_RULES+'\n'+SEMANTIC_TRACE_RULES+
      (this.activeVerification&&this.verification.active()&&(!this.hldCritic||this.verification.state.phase==='verifying')?'\n'+VERIFICATION_RULES:''):role==='critic'&&stage==='audit'?PROMPTS.critic_audit:
      role==='critic'&&stage==='check'?PROMPTS.critic_check:
      role==='critic'&&stage==='verify'?PROMPTS.critic_verify:PROMPTS[role];
    if(this.adaptiveRecovery)system+='\n'+RECOVERY_RULES[role]+(role==='critic'?'\n'+SHARED_EVIDENCE_RULES:'');
    if(this.routeExecution&&EXECUTION_RULES[role])system+='\n'+EXECUTION_RULES[role];
    if(this.controls&&CONTROL_RULES[role])system+='\n'+CONTROL_RULES[role];
    if(this.hldCritic&&role==='critic'&&stage==='verdict') {
      system=HLD_GUI_VERDICT;
      if(this.reliableEvidence)system=system.replace('cite supplied T keyframes and their actual E action, with K check coverage. An event frame proves\nonly that time-local event. G0 and final_state goals still need current visible_result evidence.',
        'cite supplied F or T frames linked to actual E observations with K check coverage. An event frame proves only that time-local event. Apply the explicit evidence_rules and basis extensions below for G0, final_state and response obligations.');
      // No prior model audit, memory, or optimistic progress labels prime acceptance.
      for(const key of ['review','completion_audit','feedback','loop_candidate','candidate_observation_risks'])delete payload[key];
    }
    if(this.plannerContract&&role==='planner'&&stage==='contract') {
      system=PLANNER_CONTRACT;
      if(this.goalPolicyV061)system+='\n'+GOAL_POLICY_V061;
      payload={task_id:this.taskId,original_task:this.instruction,stage,frame_id:this.state.current};
      return {system,payload,images:visual.frames.filter(f=>f.id===this.state.current)};
    }
    if(this.hldCritic&&role==='critic') {
      payload=criticPayload(payload,visual,keyframes);
      if(this.reliableEvidence) {
        payload.proposed_answer=this.state.proposedAnswer??null;
        payload.answer_revision=this.state.answerRevision??0;
        payload.evidence_catalog=evidenceCatalog(this.state);
        payload.retained_goal_evidence=clone(this.state.goalEvidence);
        payload.evidence_rules='Retained bindings and retrieval hints are not verdicts. Inspect supplied raw images. Final-state evidence may be reused only when catalog fresh=true; historical facts may use F or T frames. Candidate answer is an untrusted deliverable, never proof.';
        system+='\nFor missing archived pictures, return {decision:"retrieve",frame_ids:["F..."],reason:"which requirement needs them"}; use only IDs from evidence_catalog. No GUI actions occur during retrieval. For G0 use basis="goal_coverage" after all other obligations are met. For a response-only goal use basis="answer" and answer_revision from the payload, checking proposed_answer against cited raw screenshots. Never require a screenshot of an answer sent to the user. Historical_event may cite ordinary F frames or T frames linked to supplied E observations. Current-state goals can cite earlier raw evidence marked fresh=true; observation-only scrolling/waiting does not invalidate it. Lost evidence requires retrieval, not repetition of writes.';
        this.event('critic_evidence_supplied',{stage,frame_ids:visual.frames.map(f=>f.id),evidence_ids:visual.transitions.map(t=>t.id),answer_revision:this.state.answerRevision??0});
      }
      system+='\nOther roles completion/progress opinions are omitted. Check raw evidence neutrally; do not presume success or failure. Historical T frames are time-local observations tied to E actions; inspect their original pixels. OCR is only a retrieval hint. Historical events cannot prove current persistence. Audit checklist omissions against G0.';
    }
    if(role==='critic')system+='\n'+CRITIC_CONDITION_RULES;
    if(this.goalPolicyV061)system+='\n'+GOAL_POLICY_V061;
    if(managed) {
      const baselineStructured=this.taskMemoryEnabled?this.guiContext.view(query,this.state.current):emptyLocalArchive();
      const presentation=this.contextEvolution?.present({role,memories:selection.shown,structured:baselineStructured,
        currentFrame:this.state.current,pinnedIds:[...(route.active_route?.memory_use??[]).map(m=>m.id),
          ...(this.controls&&/^M\d+$/.test(this.controls.state.history?.request?.id??'')?[this.controls.state.history.request.id]:[])]});
      const harnessInfo=this.harnessEvolution?organizeHarnessInformation(baselineStructured,this.harnessEvolution.policy,
        harnessQuery,this.state.current,[...(route.active_route?.evidence_ids??[]),
          ...recalled.filter(m=>harnessPins.includes(m.id)).flatMap(m=>m.evidence_ids??[])]):null;
      const activeHarnessInfo=this.harnessEvolution?.mode==='enforce'?harnessInfo:null;
      const executionStructured=clone(baselineStructured),executionProtected={};
      if(this.collaborationEvolution?.execution_policy)for(const field of ['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions']) {
        const result=this.executionPolicy('information',role,baselineStructured[field]??[],{query:harnessQuery,stage,category:field,
          pinned_ids:[...(route.active_route?.evidence_ids??[]),...recalled.filter(m=>harnessPins.includes(m.id)).flatMap(m=>m.evidence_ids??[])]});
        executionStructured[field]=result.records;executionProtected[field]=result.protected_keys;
      }
      const structured=policyEnforced?executionStructured:activeHarnessInfo?.structured??presentation?.structured??baselineStructured;
      const displayedSelection=presentation?{...selection,shown:presentation.memories}:selection;
      let informationChanged=false;
      if(this.harnessEvolution) {
        // Count actual candidate output differences, including budget effects.
        // Shadow computes these locally while returning the native request.
        const projected=p=>({structured:p.structured_context,evidence:p.evidence,semantic:p.semantic_trace});
        const nativeInfo=role==='solver'?projected(solverContext(payload,baselineStructured,candidateSelection,this.contextBudget)):baselineStructured;
        const candidateInfo=role==='solver'?projected(solverContext(payload,harnessInfo.structured,candidateSelection,this.contextBudget,
          harnessInfo.protectedStructured)):harnessInfo.structured;
        informationChanged=JSON.stringify(nativeInfo)!==JSON.stringify(candidateInfo);
      }
      if(role==='solver')payload=solverContext(payload,structured,displayedSelection,this.contextBudget,
        policyEnforced?executionProtected:activeHarnessInfo?.protectedStructured??presentation?.protectedStructured);
      else {
        payload.memory=displayedSelection.shown;
        payload.structured_context=structured;
        payload.memory_budget={reserved_chars:this.contextBudget.memoryChars,used_chars:selection.usedChars,
          omitted_ids:selection.omitted,whole_records:true};
      }
      system+='\n'+CONTEXT_RULES;
      this.state.supplied[role].evidence_ids=Object.keys(payload.evidence);
      this.state.supplied[role].memory_ids=payload.memory.map(m=>m.id);
      this.event('structured_context_supplied',{role,frame_id:this.state.current,
        memory_ids:this.state.supplied[role].memory_ids,memory_chars:selection.usedChars,
        omitted_memory_ids:selection.omitted,payload_chars:JSON.stringify(payload).length,
        management:payload.context_management??null});
      if(this.harnessEvolution) {
        const decision=harnessDecision(this.harnessEvolution,role,baselineSelection.shown,candidateSelection.shown,
          baselineStructured,harnessInfo);
        decision.information_changed=informationChanged;
        const previous=this.state.events.findLast(e=>e.type==='harness_evolution_decision');
        const record={frame_id:this.state.current,...decision};
        if(!previous||JSON.stringify({...previous,type:undefined,step:undefined})!==JSON.stringify(record))
          this.event('harness_evolution_decision',record);
      }
      if(presentation) {
        const decision={frame_id:this.state.current,...presentation.decision};
        const previous=this.state.events.findLast(e=>e.type==='context_evolution_decision');
        if(!previous||JSON.stringify({...previous,type:undefined,step:undefined})!==JSON.stringify(decision))
          this.event('context_evolution_decision',decision);
      }
    }
    if(!this.taskMemoryEnabled) {
      payload=projectTaskLocalPayload(payload,this);
      system=localOnlyPrompt(system,role);
    }
    ({system,payload}=this.collaborationContext(role,payload,system));
    return {system,payload,images:visual.frames};
  }
  acceptContract(answer,author) {
    check(!this.state.contractReady,'obligations immutable');
    if(this.goalPolicyV061)check(answer.contract_review?.reviewer==='critic'&&
      answer.contract_review.version==='0.6.1'&&answer.contract_review.frame_id===this.state.current&&
      ['accept','revise'].includes(answer.contract_review.decision)&&txt(answer.contract_review.reason),
      'public contract needs current-frame Critic entailment review');
    check(Array.isArray(answer.obligations)&&answer.obligations.length>0,'obligations required');
    const ids=new Set();
    for(const o of answer.obligations) {
      check(/^G\d+$/.test(o.id)&&!ids.has(o.id)&&txt(o.quote)&&this.instruction.includes(o.quote)&&txt(o.predicate),'invalid public obligation');ids.add(o.id);
      if(author==='planner')check(txt(o.evidence_requirement)&&['final_state','historical_event'].includes(o.temporal_scope),'require evidence requirement and temporal scope');
    }
    const rows=answer.obligations.map((o,i)=>({id:ids.has('G0')?`G${i+1}`:o.id,quote:o.quote,predicate:o.predicate,
      ...(author==='planner'?{evidence_requirement:o.evidence_requirement,temporal_scope:o.temporal_scope,evidence_type:o.evidence_type??'visual'}:{})}));
    this.state.obligations.push(...rows);this.state.contractReady=true;
    this.state.contractVersion={version:1,author,hash:digest(this.state.obligations)};
    if(this.goalPolicyV061){this.state.contractVersion.version=2;this.state.contractVersion.review=clone(answer.contract_review);}
    this.event('acceptance_checklist_frozen',{...this.state.contractVersion,obligations:clone(this.state.obligations)});
  }
  refs(role, ids, minimum=1, field='evidence_ids') {
    const allowed=[...(this.state.supplied[role]?.evidence_ids??[]),
      ...(role==='planner'&&this.controls?(this.state.supplied.planner?.control_ids??[]):[])];
    const valid=Array.isArray(ids)&&ids.length>=minimum&&new Set(ids).size===ids.length&&
      ids.every(id=>allowed.includes(id));
    const invalid=Array.isArray(ids)?ids.filter(id=>!allowed.includes(id)):ids;
    check(valid,'unknown or missing evidence IDs; '+JSON.stringify({field,received:ids,
      invalid_ids:invalid,minimum,unique_required:true,allowed_ids:allowed}));
  }
  apply(role, answer, stage=null) {
    check(this.state.supplied[role], 'role must see context before answering');
    check(this.state.supplied[role].frame_id===this.state.current,'role context is stale');
    if(this.reliableEvidence&&role==='critic')check(this.state.supplied.critic.answer_revision===(this.state.answerRevision??0),'critic answer context is stale');
    let collaborationReviews=[];
    if(this.collaborationEvolution?.mode==='enforce'&&['planner','monitor'].includes(role)&&stage!=='contract') {
      const exposure=this.state.collaboration.exposures[role];
      check(exposure&&this.state.supplied[role].collaboration_exposure_id===exposure.exposure_id,'collaboration context required');
      check(exposure.handoff_revision===this.state.collaboration.next_handoff,'stale collaboration handoff context');
      collaborationReviews=validateReviews(answer,exposure,this.state.supplied[role],this.state,this.planner.state.active);
    }
    let draftControls=null;
    if(this.controls&&['planner','monitor'].includes(role)&&stage!=='contract') {
      check(this.state.supplied[role].control_revision===this.controls.clock.state.steps,'role control context is stale');
      draftControls=new GUIControls(this.taskId,this.controls.snapshot());
      if(answer.hld_update)draftControls.update(answer.hld_update,this,this.state.supplied[role],role);
      for(const r of [answer.memory_review].flat().filter(Boolean))if(['apply','justified_retry'].includes(r.decision))
        check(!(r.ids??[]).some(id=>draftControls.state.disputes[id]),'disputed memory requires recheck');
    }
    if(role==='planner'&&stage==='contract') {
      check(this.plannerContract,'Planner contract disabled');this.acceptContract(answer,'planner');
    } else if(role==='converter') {
      check(this.state.lastConverterAttemptFrame!==this.state.current||
        !this.state.activeRoleErrors.converter&&this.semantic.pending(this.state.transitions).length>0,
        'converter already attempted for current frame');
      const supplied=this.state.supplied.converter;
      this.semantic.apply(answer,{currentFrameId:this.state.current,frame_ids:supplied.frame_ids,
        evidence:Object.fromEntries(supplied.evidence_ids.map(id=>[id,this.state.evidence[id]]))});
      this.state.lastConverterAttemptFrame=this.state.current;
      this.event('semantic_trace_updated',{frame_id:this.state.current,evidence_ids:supplied.evidence_ids,
        pending_count:this.semantic.pending(this.state.transitions).length});
    } else if(role==='planner') {
      const routeFeedback=this.routeFeedbackEnabled&&this.planner.active()&&this.state.supplied.planner.evidence_ids.length&&
        (!this.controls||this.state.evidence[this.state.recent.at(-1)]?.semanticRoute===this.planner.state.active)?
        this.validateRouteFeedback(answer.route_feedback):null;
      const diagnosisRequired=this.state.supplied.planner.diagnosis_required||
        ['stalled','contradicted'].includes(routeFeedback?.outcome);
      if(diagnosisRequired) {
        check(Array.isArray(answer.diagnosis?.alternatives)&&answer.diagnosis.alternatives.length>0&&
          answer.diagnosis.alternatives.length<=2,'anomaly planning requires 1-2 diagnosis alternatives');
        for(const [index,a] of answer.diagnosis.alternatives.entries()) {
          check(txt(a.hypothesis)&&txt(a.check)&&txt(a.difference),'incomplete planner diagnosis');
          this.refs(role,a.evidence_ids,1,`diagnosis.alternatives[${index}].evidence_ids`);
        }
      }
      const visible=this.state.supplied.planner.memory_ids;
      const sourceRoute=this.planner.state.active;
      // A merged diagnosis/plan is one transaction: rejected route output must not
      // leave a partially reviewed memory or a half-updated route pool behind.
      const draftMemory=new TaskMemory(clone(this.memory.state));
      const draftPlanner=new GUIPlanner(this.planner.config,clone(this.planner.state));
      if(!this.taskMemoryEnabled)draftPlanner.state.routes=draftPlanner.state.routes.filter(r=>r.id===draftPlanner.state.active);
      draftPlanner.events=clone(this.planner.events);
      if(['stalled','contradicted'].includes(routeFeedback?.outcome))
        draftPlanner.queue('goal_'+routeFeedback.outcome,routeFeedback.evidence_ids);
      const reviews=Array.isArray(answer.memory_review)?answer.memory_review:[answer.memory_review];
      if(visible.length) {
        check(reviews.length>0,'memory_review must contain a review');
        const reviewed=new Set();
        for(const review of reviews) {
          draftMemory.review(review,visible);
          for(const id of review.ids) {
            check(!reviewed.has(id),'memory_review has duplicate or conflicting memory decisions');
            reviewed.add(id);
          }
        }
      }
      draftPlanner.started(this.state.step);
      const supplied=Object.fromEntries(this.state.supplied.planner.evidence_ids.map(id=>[id,this.state.evidence[id]]));
      if(this.controls)Object.assign(supplied,this.controls.clock.evidence());
      for(const id of this.state.supplied.planner.frame_ids) {
        const frame=this.state.frames.find(f=>f.id===id);
        supplied[id]={id,kind:'visual_observation',frame_ids:[id],sha256:frame.sha256,
          complete:false,executed:false,task_progress:'unassessed'};
      }
      let draftExecution=null;
      if(this.routeExecution) {
        const decision=executionDecision(answer,draftPlanner,supplied);
        if(routeFeedback?.outcome==='contradicted')check(decision.kind==='switch','a refuted route premise cannot be retained');
        if(sourceRoute) {
          const latest=this.state.recent.at(-1),control=this.controls&&draftPlanner.state.pending?.kind==='control_rejection_stall'?
            this.controls.clock.state.controls.at(-1)?.id:null;
          check(decision.evidence_ids.includes(latest)||control&&decision.evidence_ids.includes(control),
            'execution_decision needs latest executed transition or active control rejection');
        }
        const oldState=clone(draftPlanner.state);
        const normalized=draftPlanner.acceptGUI(answer,supplied,this.state.step,decision);
        const changed=sourceRoute&&sourceRoute!==draftPlanner.state.active;
        check(!changed||decision.kind==='switch','route change requires switch execution_decision');
        const contract=changed?switchContract(answer,normalized,oldState,supplied,this.state.obligations):null;
        draftExecution=new RouteExecution(this.taskId,this.routeExecution.snapshot());
        draftExecution.plan(sourceRoute,draftPlanner.state.active,decision,contract,this.state.step);
      } else {
        const normalized=normalizePlan(answer,draftPlanner.state);
        draftPlanner.accept(normalized,supplied,this.state.step);
      }
      this.memory=draftMemory;this.planner=draftPlanner;this.state.lastPlan=this.state.step;
      draftControls?.planned(this.planner.state.active);
      if(draftExecution){this.routeExecution=draftExecution;this.flushRouteExecution();}
      if(routeFeedback) {
        this.state.routeFeedback.push({...clone(routeFeedback),step:this.state.step});
        this.state.routeFeedback=this.state.routeFeedback.slice(-128);
        for(const item of routeFeedback.checks) {
          const old=this.state.goalIssues[item.goal_id];
          const latest=Math.max(...routeFeedback.evidence_ids.map(id=>Number(id.slice(1))));
          if(item.status==='contradicted')this.state.goalIssues[item.goal_id]={...clone(item),step:this.state.step,latest_evidence:latest};
          else if(item.status==='supported'&&old&&latest>old.latest_evidence)delete this.state.goalIssues[item.goal_id];
        }
        this.event('route_goal_feedback',routeFeedback);
      }
      if(diagnosisRequired) {
        this.state.diagnosis={...clone(answer.diagnosis),frame_id:this.state.current,
          source_route:sourceRoute,selected_route:this.planner.state.active};
        this.event('planner_diagnosis',this.state.diagnosis);
      }
      if(visible.length) {
        const effect={route:this.planner.state.active,review:clone(answer.memory_review),causal_benefit_proven:false};
        this.planner.active().memory_use=reviews.flatMap(review=>review.ids.filter(()=>!this.adaptiveRecovery||
          ['apply','different_route','justified_retry'].includes(review.decision)).map(id=>({id,
          decision:review.decision,reason:review.reason})));
        this.state.memoryEffects.push(effect);this.event('memory_route_binding',effect);
      }
    } else if(role==='monitor') {
      // Separate explicitly supplied frame citations; never manufacture transitions.
      answer=clone(answer);
      check(answer.memories===undefined||Array.isArray(answer.memories),'monitor memories must be an array');
      for(const [index,item] of [answer,...(answer.memories??[])].entries()) {
        const field=index===0?'evidence_ids':`memories[${index-1}].evidence_ids`;
        check(Array.isArray(item.evidence_ids),'unknown or missing evidence IDs; '+JSON.stringify({field,
          received:item.evidence_ids,allowed_ids:this.state.supplied.monitor.evidence_ids,minimum:1}));
        const frames=item.evidence_ids.filter(id=>/^F\d+$/.test(id));
        check(frames.every(id=>this.state.supplied.monitor.frame_ids.includes(id)),'unknown monitor frame');
        item.frame_ids=[...new Set([...(item.frame_ids??[]),...frames])];
        check(item.frame_ids.every(id=>this.state.supplied.monitor.frame_ids.includes(id)),'unknown monitor frame');
        item.evidence_ids=item.evidence_ids.filter(id=>!frames.includes(id));
        this.refs(role,item.evidence_ids,1,field);
      }
      check(['progress','stalled','uncertain','regression'].includes(answer.verdict)&&txt(answer.reason),'invalid monitor verdict');
      if(answer.verdict==='stalled')check(answer.evidence_ids.length>=2,
        'stalled needs at least 2 executed-transition evidence IDs supporting repeated lack of progress; use uncertain for one ineffective action, never add irrelevant history');
      this.refs(role,answer.evidence_ids,answer.verdict==='stalled'?2:1);
      check(answer.evidence_ids.includes(this.state.recent.at(-1)), 'monitor needs latest transition');
      let draftExecution=null;
      if(this.routeExecution&&this.state.supplied.monitor.route_review_required) {
        check(this.state.supplied.monitor.route_attempt_id===this.routeExecution.active()?.id,'monitor route attempt context is stale');
        draftExecution=new RouteExecution(this.taskId,this.routeExecution.snapshot());
        draftExecution.review(answer.route_execution_review,{evidence:this.state.evidence,
          supplied:this.state.supplied.monitor,step:this.state.step});
      }
      // Reject malformed latest-action feedback before committing the route review.
      if(this.adaptiveRecovery&&answer.latest_action) {
        const latest=answer.latest_action;
        check(latest.evidence_id===this.state.recent.at(-1)&&
          ['effective','ineffective','pending','uncertain'].includes(latest.outcome)&&txt(latest.reason),'invalid latest-action assessment');
        if(latest.outcome==='ineffective')check(txt(latest.next_step),'ineffective action needs a recovery action');
      }
      if(draftExecution) {
        this.routeExecution=draftExecution;this.flushRouteExecution();
        if(this.routeExecution.active()?.outcome==='supported'&&this.planner.state.pending?.kind==='route_window') {
          this.planner.state.pending=null;this.planner.active().reviewed_at=this.planner.active().executions;
        }
      }
      this.state.lastMonitor=this.state.step;
      if(this.adaptiveRecovery) {
        const latest=answer.latest_action??{evidence_id:this.state.recent.at(-1),outcome:'uncertain',
          reason:'Monitor omitted the separate latest-action assessment',next_step:'Inspect the outcome of the latest GUI action'};
        check(latest.evidence_id===this.state.recent.at(-1)&&
          ['effective','ineffective','pending','uncertain'].includes(latest.outcome)&&txt(latest.reason),'invalid latest-action assessment');
        if(latest.outcome==='ineffective')check(txt(latest.next_step),'ineffective action needs a recovery action');
        answer.latest_action=clone(latest);
        if(latest.outcome==='ineffective') {
          const item={id:`U${this.state.step}`,step:this.state.step,evidence_id:latest.evidence_id,
            reason:latest.reason,next_step:latest.next_step,status:'pending'};
          this.state.recoveryItems.push(item);this.event('recovery_action_required',item);
        } else if(latest.outcome==='effective') {
          for(const item of this.state.recoveryItems.filter(r=>r.status==='pending'&&r.step<this.state.step)) {
            item.status='superseded_by_effective_action';item.review_evidence=latest.evidence_id;
          }
        }
        this.state.recoveryItems=this.state.recoveryItems.slice(-32);
        const outcome=this.state.memoryOutcomes.find(r=>r.evidence_id===latest.evidence_id);
        if(outcome){outcome.semantic_result=clone(latest);this.event('memory_action_reviewed',outcome);}
      }
      if(['stalled','regression'].includes(answer.verdict)) {
        const active=this.planner.state.active;
        if(answer.evidence_ids.filter(id=>this.state.evidence[id].semanticRoute===active).length>=2)
          this.planner.queue('visual_monitor_stalled',answer.evidence_ids);
      }
      for(const candidate of (this.taskMemoryEnabled?answer.memories??[]:[])) {
        try {
          this.refs(role,candidate.evidence_ids);
          if(draftControls&&candidate.gui_object_ids)check(Array.isArray(candidate.gui_object_ids)&&candidate.gui_object_ids.length<=8&&
            new Set(candidate.gui_object_ids).size===candidate.gui_object_ids.length&&candidate.gui_object_ids.every(id=>
            draftControls.state.objects[id]?.status==='observed'&&draftControls.state.objects[id].frame_id===this.state.current),'memory objects need current observation');
          if(draftControls&&candidate.gui_object_ids?.length)check(candidate.evidence_ids.includes(this.state.recent.at(-1)),
            'current GUI memory binding needs latest executed evidence');
          const item=this.memory.admit({...candidate,targets:[],claim_type:'hypothesis'},this.state.evidence,
            this.state.supplied.monitor.evidence_ids,'unknown:visual',{},'visual_monitor');
          if(draftControls)draftControls.bindMemory(item,candidate.gui_object_ids??[],this);
          this.visual.attachMemory({taskId:this.taskId,memory:this.memory,memoryId:item.id,transitionIds:item.evidence_ids});
          this.event('memory_admitted',{id:item.id,evidence_ids:item.evidence_ids,status:item.status});
        } catch(error) { this.event('memory_rejected',{reason:error.message}); }
      }
      this.state.feedback.push({role,step:this.state.step,verdict:answer.verdict,reason:answer.reason,
        evidence_ids:answer.evidence_ids,latest_action:answer.latest_action??null});
    } else if(role==='critic') {
      if(stage==='verdict') {
        check(this.hldCritic,'HLD GUI Critic disabled');
        check(!this.state.criticControl.blocked[reviewKey(this.state)],'unchanged review circuit is open');
        if(this.reliableEvidence&&answer.decision==='retrieve') {
          check(Array.isArray(answer.frame_ids)&&answer.frame_ids.length>0&&answer.frame_ids.length<=8&&txt(answer.reason),'retrieval needs 1-8 archived frames and reason');
          check(answer.frame_ids.every(id=>this.state.frames.some(f=>f.id===id)),'unknown archived frame');
          check(answer.frame_ids.some(id=>!this.state.supplied.critic.frame_ids.includes(id)),'requested evidence already supplied');
          this.state.requestedEvidence=[...new Set(answer.frame_ids)];
          for(const t of this.state.transitions)
            if(validObservation(this.state,t.id)&&answer.frame_ids.some(id=>supportsFrame(this.state,t.id,id)))
              this.verification.observe(null,{id:t.id,step:this.state.step,receipt:t.receipt});
          this.event('critic_evidence_requested',{frame_ids:answer.frame_ids,reason:answer.reason});
          return this.schedule();
        }
        // Validation is pure: no partial accept/check closure if any field is invalid.
        const result=validateVerdict(answer,this.state,this.verification.state);
        if(this.reliableEvidence)rememberAssessments(this.state,answer);
        this.state.completionAudit=result.audit;this.state.review=result.review;
        this.verification.finish(result.accepted,this.state.current);
        if(result.accepted){this.state.goalIssues=result.remaining;this.verification.state.checks.forEach(c=>c.status='observed');}
        else this.releaseCritic(answer.assessments.some(a=>a.status==='unmet')||result.audit.decision==='mismatch'?'task_gap':'needs_inspection',
          answer.assessments.filter(a=>a.status!=='met').map(a=>a.next_step).join('; ')||result.audit.next_step);
        this.event('hld_gui_verdict',{...result.review,review_key:reviewKey(this.state)});
      } else if(stage==='verify') {
        check(this.activeVerification,'active verification disabled');
        if(this.hldCritic)check(!this.state.criticControl.blocked[reviewKey(this.state)],'unchanged review circuit is open');
        this.verification.begin(answer,this.state.obligations,this.state.current,this.state.step,
          this.adaptiveRecovery?this.state.supplied.critic.evidence_ids.map(id=>this.state.evidence[id]).filter(e=>
            this.reliableEvidence?validObservation(this.state,e.id):
            (e.frame_ids.at(-1)===this.state.current||this.hldCritic&&this.state.transientFrames.some(f=>f.evidence_id===e.id&&this.state.supplied.critic.frame_ids.includes(f.id)))&&e.executed&&e.complete&&e.action&&e.id&&
            (!this.hldCritic||(e.action.inspection===true&&
              this.state.transitions.find(t=>t.id===e.id)?.receipt.status!=='failure'))):[]);
        this.state.review=null;this.state.completionAudit=null;
        this.event('verification_requested',{checks:this.verification.view().checks});
      } else if(stage==='check') {
        check(this.activeVerification,'active verification disabled');
        this.refs('critic',answer.evidence_ids);
        check(answer.frame_ids?.every(id=>this.state.supplied.critic.frame_ids.includes(id)),'unknown verification frame');
        this.verification.reviewCheck(answer,this.state.current,this.state.step);
        this.event('verification_check_review',answer);
        if(answer.decision==='mismatch')this.rejectVerification(answer.reason+'; '+answer.next_step);
      } else if(stage==='audit') {
        check(['supported','inspect','mismatch'].includes(answer.decision),'invalid independent task audit');
        for(const key of ['target','requested_effect','observed_effect','reason'])check(txt(answer[key]),`audit ${key} required`);
        check(Array.isArray(answer.frame_ids)&&answer.frame_ids.includes(this.state.current)&&answer.frame_ids.every(id=>this.state.supplied.critic.frame_ids.includes(id)),'audit needs supplied current screenshot');
        check(typeof answer.equivalent==='boolean'&&Array.isArray(answer.unverified)&&answer.unverified.every(txt),'invalid audit equivalence or gaps');
        if(answer.decision==='supported')check(answer.equivalent&&answer.unverified.length===0,'unresolved semantic mismatch cannot pass audit');
        else check(txt(answer.next_step),'audit needs concrete next inspection');
        this.state.completionAudit={...clone(answer),frame:this.state.current};
        this.event('independent_task_audit',this.state.completionAudit);
      } else if(stage==='plan') {
        check(!this.plannerContract,'Checklist belongs to Planner');this.acceptContract(answer,'critic');
      } else {
        check(this.state.contractReady,'critic contract missing');
        check(['accept','revise','insufficient'].includes(answer.decision)&&Array.isArray(answer.assessments),'invalid critic decision');
        const ids=new Set(), known=this.state.obligations.map(o=>o.id),remainingIssues=clone(this.state.goalIssues);
        for(const a of answer.assessments) {
          check(known.includes(a.id)&&!ids.has(a.id)&&['met','unmet','unknown'].includes(a.status)&&txt(a.reason),'invalid obligation assessment');ids.add(a.id);
          check(Array.isArray(a.frame_ids)&&a.frame_ids.every(id=>this.state.supplied.critic.frame_ids.includes(id)),'unknown critic frame');
          if(a.status==='met') {
            check(a.basis==='visible_result'&&a.frame_ids.includes(this.state.current),'closure needs current visual evidence');
            if(this.activeVerification) {
              this.verification.validateAssessment(a);
              this.refs('critic',a.evidence_ids);
              if(remainingIssues[a.id]) {
                check(a.evidence_ids.some(id=>Number(id.slice(1))>remainingIssues[a.id].latest_evidence),
                  'target contradiction needs newer verification evidence');
                delete remainingIssues[a.id];
              }
            }
          }
          else check(txt(a.next_step),'unresolved requirement needs next inspection');
        }
        check(ids.size===known.length,'critic must assess every obligation');
        const auditOK=!this.semanticCompletionAudit||(this.state.completionAudit?.frame===this.state.current&&this.state.completionAudit?.decision==='supported');
        const accepted=auditOK&&answer.decision==='accept'&&answer.assessments.every(a=>a.status==='met');
        if(accepted)this.state.goalIssues=remainingIssues;
        this.state.review={...clone(answer),accepted,frame:this.state.current,official_success:null};
        if(this.activeVerification)this.verification.finish(accepted,this.state.current);
        this.event('completion_review',this.state.review);
      }
    } else throw new Error('unknown role');
    if(draftControls) {
      if(role==='monitor')draftControls.unavailable(this);
      this.controls=draftControls;this.flushControls();
    }
    delete this.state.activeRoleErrors[role];
    if(this.guiContext&&this.taskMemoryEnabled)this.guiContext.capture(this,role);
    this.event('role_applied',{role,stage});
    this.collaborationAccepted(role,answer,stage,collaborationReviews);
    if(role==='monitor'&&this.harnessEvolution) {
      const latest=answer.latest_action,eid=latest?.evidence_id,row=this.state.evidence[eid];
      if(eid===this.state.recent.at(-1)&&row?.executed&&row.complete&&
          ['success','unknown'].includes(row.receipt_status)&&['effective','ineffective'].includes(latest?.outcome)&&
          !this.state.events.some(e=>e.type==='harness_evolution_feedback'&&e.evidence_id===eid)) {
        const outcome=this.state.memoryOutcomes.find(r=>r.evidence_id===eid);
        const memoryUsed=(outcome?.memory_use??[]).some(m=>['apply','justified_retry'].includes(m.decision)&&
          this.memory.state.items.some(item=>item.id===m.id));
        this.event('harness_evolution_feedback',{policy_id:this.harnessEvolution.policy_id,evidence_id:eid,
          outcome:latest.outcome,memory_failure:latest.outcome==='ineffective'&&memoryUsed,causal_benefit_proven:false});
      }
    }
    if(role==='monitor'&&this.contextEvolution) {
      const outcome=this.state.memoryOutcomes.find(r=>r.evidence_id===this.state.recent.at(-1));
      const update=this.contextEvolution.observe(this,outcome);
      if(update)this.event('context_evolution_updated',update);
    }
    for(const e of this.planner.drain())this.event(e.event,e);
    return this.schedule();
  }
  roleError(role, reason) {
    check(['converter','planner','solver','monitor','critic'].includes(role),'unknown role');
    const error={role,reason:String(reason).slice(0,400),step:this.state.step};
    this.state.roleErrors.push(error);this.state.activeRoleErrors[role]=clone(error);
    if(role==='planner') {this.state.lastPlan=this.state.step;this.planner.unavailable(String(reason),this.state.step);this.controls?.planned();}
    if(role==='monitor') {
      this.state.lastMonitor=this.state.step;
      this.routeExecution?.unavailable(this.state.step,String(reason));this.flushRouteExecution();
      this.controls?.unavailable(this);this.flushControls();
    }
    if(role==='converter')this.state.lastConverterAttemptFrame=this.state.current;
    this.event('role_unavailable',{role,reason:String(reason).slice(0,400)});
  }
  validateRouteFeedback(value) {
    check(value&&value.route_id===this.planner.state.active&&
      ['progress','stalled','contradicted','unknown'].includes(value.outcome)&&txt(value.reason),
      'route_feedback needs the active route, outcome and reason');
    this.refs('planner',value.evidence_ids,1,'route_feedback.evidence_ids');
    check(value.evidence_ids.includes(this.state.recent.at(-1)), 'route_feedback needs latest executed transition');
    check(value.evidence_ids.every(id=>this.state.evidence[id].semanticRoute===value.route_id),
      'route_feedback must cite the route actually executed');
    check(Array.isArray(value.checks)&&value.checks.length>0,'route_feedback needs public goal checks');
    const known=new Set(this.state.obligations.map(o=>o.id)),seen=new Set();
    for(const item of value.checks) {
      check(known.has(item.goal_id)&&!seen.has(item.goal_id)&&
        ['supported','contradicted','unknown'].includes(item.status)&&txt(item.reason),
        'invalid public goal check');
      seen.add(item.goal_id);
    }
    check(seen.has('G0'),'route_feedback must check the full original task G0');
    check(Object.keys(this.state.goalIssues).every(id=>seen.has(id)),
      'route_feedback must revisit unresolved target contradictions');
    if(!this.adaptiveRecovery) {
    check(value.outcome!=='progress'||value.checks.some(x=>x.status==='supported')&&
      !value.checks.some(x=>x.status==='contradicted'), 'contradicted target cannot count as route progress');
    check(!value.checks.some(x=>x.status==='contradicted')||value.outcome==='contradicted',
      'target contradiction must remain explicit');
    } else if(value.outcome==='contradicted') {
      check(value.route_refuted===true&&txt(value.refutation),
        'route contradiction requires an explicit refuted premise, not an unfinished goal');
    }
    return clone(value);
  }
  rejectVerification(reason) {
    check(this.activeVerification,'active verification disabled');
    this.verification.finish(false,this.state.current);
    const ids=this.state.recent.slice(-2);
    if(ids.length)this.planner.queue('completion_mismatch',ids);
    this.state.feedback.push({role:'critic',verdict:'verification_failed',reason,evidence_ids:ids});
    this.event('verification_rejected',{reason,evidence_ids:ids});
  }
  completionCandidate(value) {
    check(this.activeVerification&&txt(value),'completion candidate text required');
    this.state.completionCandidate={frame:this.state.current,attribution:'untrusted Solver proposal',text:value.slice(-12000)};
    this.event('completion_candidate_recorded',{frame:this.state.current});
  }
  failureReview(value) {
    check(this.goalPolicyV061,'failure review policy disabled');
    check(value&&['continue','complete','fail'].includes(value.decision),'invalid failure review decision');
    check(['met','unmet','unknown'].includes(value.goal_status)&&
      ['none','recoverable','irreducible','uncertain'].includes(value.blocker_type),'invalid failure goal/blocker status');
    check(txt(value.reason)&&txt(value.next_step)&&Array.isArray(value.frame_ids)&&
      value.frame_ids.length===1&&value.frame_ids[0]===this.state.current,'failure review needs current screenshot and next step');
    check(Array.isArray(value.evidence_ids)&&value.evidence_ids.every(id=>this.state.supplied.critic?.evidence_ids.includes(id)),
      'failure review has unsupplied evidence');
    if(value.decision==='fail')check(value.goal_status==='unmet'&&value.blocker_type==='irreducible',
      'FAIL requires an unmet original goal and irreducible blocker');
    if(value.decision==='complete')check(value.goal_status==='met','complete requires met original goal');
    this.state.failureReview={...clone(value),frame:this.state.current,version:'0.6.1'};
    this.event('failure_review_recorded',this.state.failureReview);
    return {allowed:value.decision==='fail'};
  }
  proposedAnswer(value) {
    check(this.reliableEvidence,'objective answer channel disabled');
    check(value===null||typeof value==='object'&&!Array.isArray(value),'answer must be an object');
    if(value!==null) {
      check(['RETRIEVE','NAVIGATE','MUTATE'].includes(value.task_type),'unsupported answer task_type');
      check(['SUCCESS','UNKNOWN_ERROR','ACTION_NOT_ALLOWED_ERROR','PERMISSION_DENIED_ERROR','NOT_FOUND_ERROR','DATA_VALIDATION_ERROR','FAILURE','FAIL','NOT_FOUND','INFEASIBLE'].includes(value.status)&&Object.hasOwn(value,'retrieved_data'),'invalid answer schema');
      check(value.task_type!=='RETRIEVE'||value.status!=='SUCCESS'||Array.isArray(value.retrieved_data),'successful retrieval needs answer list');
      check(JSON.stringify(value).length<=20000,'answer too long');
    }
    const clean=value===null?null:{task_type:value.task_type,status:value.status,retrieved_data:clone(value.retrieved_data)};
    if(JSON.stringify(clean)!==JSON.stringify(this.state.proposedAnswer??null)) {
      this.state.proposedAnswer=clean;this.state.answerRevision=(this.state.answerRevision??0)+1;
      this.state.review=null;this.state.completionAudit=null;
      if(this.verification.state.phase==='verified')this.verification.state.phase='verifying';
    }
    return {revision:this.state.answerRevision??0};
  }
  recover(kind,reason) {
    check(this.adaptiveRecovery,'adaptive recovery is disabled');
    if(kind==='contract') {
      this.state.contractReady=true;this.event('original_task_contract_retained',{reason});
      return this.schedule();
    }
    if(kind==='verification_protocol') {
      // Keep valid checks and their actual evidence. A malformed reply is not
      // a task contradiction and must not restart the complete verification plan.
      this.state.review=null;
    }
    const item={id:`U${this.state.step}-${this.state.recoveryItems.length}`,step:this.state.step,
      reason:String(reason),next_step:String(reason),status:'pending',kind};
    this.state.recoveryItems.push(item);this.event('recoverable_control_issue',item);
    if(kind==='solver_failure') {
      const failed=[...new Set(this.state.recoveryItems.filter(r=>r.status==='pending'&&r.evidence_id&&
        this.state.evidence[r.evidence_id]?.semanticRoute===this.planner.state.active).map(r=>r.evidence_id))];
      if(failed.length>=2||this.state.loopCandidate?.step===this.state.step)
        this.planner.queue('solver_recovery',failed.length>=2?failed.slice(-2):this.state.loopCandidate.evidence_ids);
    }
    return this.schedule();
  }
  releaseCritic(kind,reason) {
    check(this.hldCritic&&txt(reason),'HLD Critic recovery needs a reason');
    const key=reviewKey(this.state);
    this.state.criticControl.blocked[key]={kind,reason,frame:this.state.current};
    this.verification.state.phase=kind==='protocol'?'review_unavailable':'needs_revision';
    this.verification.state.verified_frame=null;
    if(kind==='protocol')this.state.review=null;
    const ids=this.state.recent.slice(-2);
    this.planner.queue(kind==='task_gap'?'completion_mismatch':'route_window',ids);
    this.state.feedback.push({role:'critic',verdict:kind,reason,evidence_ids:ids,
      task_failure_proven:false});
    this.event('critic_control_released',{kind,reason,review_key:key,official_success:null});
    return this.schedule();
  }
  propose({actions,description,points=[],inspectionAction=false,objectiveCommand=null,readOnly=false,actionOperations=[]}) {
    check(!this.state.halted&&!this.state.pendingAction,'pending action must be observed before next dispatch');
    check(Array.isArray(actions)&&actions.length>0&&actions.every(txt),'actions required');
    if(actions.includes('DONE')) {
      const auditOK=!this.semanticCompletionAudit||(this.state.completionAudit?.frame===this.state.current&&this.state.completionAudit?.decision==='supported');
      const execution=this.state.mainWorkflowExecution;
      const pending=execution?.pending;
      const node=this.collaborationEvolution?.workflow?.nodes.find(n=>n.id===pending?.node_id);
      const solverOnly=execution?.status==='operation'&&node?.type==='finalize'&&node.mode==='solver_success'&&
        this.state.completionCandidate?.frame===this.state.current;
      const allowed=actions.length===1&&(solverOnly||(auditOK&&(!this.activeVerification||this.verification.allows(this.state.current))&&
        this.state.review?.accepted===true&&this.state.review.frame===this.state.current));
      this.event('completion_requested',{allowed,official_success:null});
      return {allowed,review_required:!allowed};
    }
    if(actions.includes('FAIL')) {
const reviewed=false;const allowed=false;
      this.event('failure_requested',{allowed,review_required:!reviewed,official_success:null});
      return {allowed,terminal:allowed?'failed':null,review_required:!reviewed};
    }
    check(Array.isArray(points)&&points.length<=8&&points.every(p=>Number.isFinite(p.x)&&Number.isFinite(p.y)&&
      p.x>=0&&p.x<=1&&p.y>=0&&p.y<=1),'invalid GUI click points');
    const action={name:'gui',arguments:{command:actions.join('\n'),description},description,points:clone(points)};
    if(this.routeExecution||this.controls) {
      check(Array.isArray(actionOperations)&&actionOperations.length<=128,'invalid native action operations');
      action.operations=clone(actionOperations);
    }
    const controlDecision=this.controls?.before(this,actionOperations);
    if(controlDecision&&!controlDecision.allowed) {
      this.controls.rejected(controlDecision.reason,{operations:actionOperations},'native_failure_or_result_guard');this.flushControls();
      return {...controlDecision,executed:false};
    }
    if(objectiveCommand!==null)action.objective_command=objectiveCommand;
    if(this.hldCritic)action.inspection=inspectionAction===true;
    if(this.reliableEvidence)action.read_only=readOnly===true;
    const callId=`A${this.state.step}`, key=digest(actions);
    this.controls?.dispatched(action,callId,controlDecision);this.flushControls();
    this.planner.dispatch({name:'gui',arguments:action.arguments,callId});
    const active=this.planner.active();
    const memoryUse=(active?.memory_use??[]).filter(m=>!this.controls?.state.disputes[m.id]);
    this.state.pendingAction={action,callId,key,frame:this.state.current,route:this.planner.state.active,memory_use:clone(memoryUse),
      route_attempt_id:this.routeExecution?.pending()?this.routeExecution.active().id:null};
    if(this.activeVerification&&this.verification.active()&&inspectionAction===true&&(!this.hldCritic||this.verification.state.phase==='verifying'))
      this.state.pendingAction.verification_check_id=this.verification.active().id;
    this.event('action_dispatched',{callId,key,route:this.planner.state.active,
      memory_use:clone(memoryUse),causal_benefit_proven:false});
    if(this.collaborationEvolution) {
      const exposed=this.state.collaboration.exposures.solver;
      const fresh=exposed?.delivered&&exposed.frame_id===this.state.current&&exposed.route_id===this.planner.state.active&&
        exposed.handoff_revision===this.state.collaboration.next_handoff;
      const record={version_id:this.collaborationEvolution.version_id,call_id:callId,
        exposure_id:fresh?exposed.exposure_id:null,experience_ids:fresh?clone(exposed.experience_ids):[],
        handoff_ids:fresh?clone(exposed.handoff_ids):[],frame_id:this.state.current,route_id:this.planner.state.active,
        solver_adoption:'unmeasured'};
      this.state.collaboration.actions.push(record);
      this.event('collaboration_action',record);
    }
    for(const e of this.planner.drain())this.event(e.event,e);
    return {allowed:true};
  }
  halt(reason) { this.routeExecution?.close(reason);this.flushRouteExecution();this.state.halted=reason;this.event('halt',{reason,official_success:null}); }
}
