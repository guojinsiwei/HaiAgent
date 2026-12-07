import { nonempty } from './memory.mjs';
import { clip, extractStream, stageReceiptView } from './terminal.mjs';
import {resultViews} from './exploration-learning.mjs';
const FIELDS = ['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'];
const realEvidence=(evidence,id)=>typeof id==='string'&&/^E[1-9]\d*$/u.test(id)&&Object.hasOwn(evidence,id)&&evidence[id]?.id===id;
export class StructuredContext {
  constructor(state) { this.state = state ?? { facts: [], unresolved_issues: [], incomplete_plans: [], analysis_and_conclusions: [], retired: [] }; }
  update(update, evidence) {
    const copy = structuredClone(this.state);
    for (const f of FIELDS) for (const item of update[f] ?? []) {
      if (!item || !nonempty(item.text) || !Array.isArray(item.evidence_ids) || !item.evidence_ids.length || item.evidence_ids.some(id => !realEvidence(evidence,id))) throw new Error('context item needs text and real evidence IDs');
      if (!copy[f].some(x => x.text === item.text)) copy[f].push({ ...item, status: 'evidence_linked_model_claim' });
    }
    for (const change of update.retire ?? []) {
      const item = copy[change.field]?.find(x => x.text === change.text), row = evidence[change.evidence_id];
      if (!FIELDS.includes(change.field) || !item || !['resolved','invalidated'].includes(change.status) || !realEvidence(evidence,change.evidence_id) || !row?.complete || !nonempty(change.quote) || ![row.stdout,row.stderr].some(x => x.includes(change.quote))) throw new Error('retiring context requires an exact quote from complete evidence');
      copy[change.field] = copy[change.field].filter(x => x !== item); copy.retired.push({ ...change, semanticValidity: 'unverified' });
    }
    this.state = copy;
  }
}

const HISTORY = 'kz_history id=context';
const size = value => JSON.stringify(value).length;
const fields = (value, names) => Object.fromEntries(names.filter(k=>value?.[k]!==undefined).map(k=>[k,value[k]]));
// This changes only a display. The source journal and original task stay intact.
export function fitContext(full, maxChars) {
  if (!Number.isSafeInteger(maxChars) || maxChars < 1) throw new Error('context display budget must be a positive integer');
  if (size(full) <= maxChars) return full;
  const receipt = (r, chars=180) => ({...fields(r,['id','exitCode','complete','clean','checkStatus','nativeToolError','jobId','jobStage','jobStatus']),
    command:clip(r.command??'',chars),stdout:clip(r.stdout??'',chars),stderr:clip(r.stderr??'',chars),
    state_relation:r.after===r.before&&String(r.after).startsWith('sha256:')?'unchanged_during_execution':'not_established',
    partial:true,full_ref:`kz_history id=${r.id}`});
  const gaps=full.completion?.gaps??[],goals=full.subgoals?.goals??[];
  const active=goals.find(g=>g.id===full.subgoals?.active);
  const orderedGoals=active?[active,...goals.filter(g=>g!==active)]:goals;
  const result={task:full.task,
    evidence:(full.evidence??[]).slice(-1).map(r=>receipt(r,120)),
    subgoals:{active:full.subgoals?.active??null,goals:active?[{...fields(active,['id','status','depends_on']),title:clip(active.title??'',100)}]:[],total_goals:goals.length,full_ref:HISTORY},
    completion:{status:full.completion?.status,open_gap_count:gaps.length,gaps:[],full_ref:HISTORY},
    delivery:full.delivery?{missing_count:full.delivery.missing?.length??0,unverified_count:full.delivery.unverified?.length??0,correctness:'unverified',full_ref:HISTORY}:null,
    structured:{facts:[],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[],retired:[],unresolved_count:full.structured?.unresolved_issues?.length??0,full_ref:HISTORY},
    memories:[],memory_budget:{omitted_count:full.memories?.length??0,full_ref:HISTORY},
    memory_action_contract:{required:full.memory_action_contract?.required??false,visible_ids:[],full_ref:HISTORY},
    displayOmissions:{projection:true,full_details_ref:HISTORY,instruction:'Omitted or clipped evidence remains available by E ID; omission does not establish absence or resolve a requirement.'}};
  // An oversized original instruction or an impossibly small caller budget is
  // explicit. Never silently truncate the task or delete the last receipt.
  if(size(result)>maxChars){result.displayOmissions.budget_overrun='minimum task/evidence/obligation display exceeds requested budget';return result;}
  const offer=(key,value)=>{
    const previous=result[key];result[key]=value;
    if(size(result)>maxChars){if(previous===undefined)delete result[key];else result[key]=previous;return false;}
    return true;
  };
  const note=item=>({...fields(item,['id','status','kind','evidence_ids']),text:clip(item.text??item.detail??'',220),full_ref:HISTORY});
  // Present obligations and current deliverables before route narratives.
  offer('delivery',full.delivery?{...fields(full.delivery,['status','correctness']),missing:(full.delivery.missing??[]).slice(0,8),
    unverified:(full.delivery.unverified??[]).slice(0,8),missing_count:full.delivery.missing?.length??0,unverified_count:full.delivery.unverified?.length??0,full_ref:HISTORY}:null);
  offer('subgoals',{...result.subgoals,focus:full.subgoals?.focus?{title:clip(full.subgoals.focus.title??'',240),
    targets:full.subgoals.focus.targets,depends_on:full.subgoals.focus.depends_on,verification_ref:HISTORY}:null,
    goals:orderedGoals.slice(0,8).map(g=>({...fields(g,['id','status','depends_on','evidence']),title:clip(g.title??'',120)}))});
  offer('subgoal_controller',full.subgoal_controller?{...fields(full.subgoal_controller,['mode','active','diagnostic_focus','dependency_unresolved','blocking','official_success']),
    verification_candidates:(full.subgoal_controller.verification_candidates??[]).slice(0,3).map(c=>({...fields(c,['subgoal_id','revision','evidence_id','arguments_ref','arguments_unavailable','exact_registered_check','full_ref']),
      command:clip(c.command??'',160),status:'candidate_not_verified'})),full_ref:HISTORY}:null);
  offer('completion',{...result.completion,gaps:gaps.slice(0,4).map(g=>({...fields(g,['id','status','kind']),detail:clip(g.detail??'',240),next_step:clip(g.next_step??'',220),full_ref:HISTORY}))});
  offer('structured',{...result.structured,unresolved_issues:(full.structured?.unresolved_issues??[]).slice(-3).map(note),
    incomplete_plans:(full.structured?.incomplete_plans??[]).slice(-2).map(note),
    unresolved_count:full.structured?.unresolved_issues?.length??0});
  // The latest two receipts retain actual observations, even with many routes.
  offer('evidence',(full.evidence??[]).slice(-2).map(r=>receipt(r,350)));
  // Probe results guide the next action and outrank route narratives.
  offer('exploration',full.exploration?{...fields(full.exploration,['active','advisory']),
    results:(full.exploration.results??[]).slice(0,2).map(r=>({...fields(r,['id','evidence_id','status','applicability','semantic_verified','task_success']),
      hypothesis:clip(r.hypothesis??'',120),evidence:r.evidence,next_use:clip(r.next_use??'',180),full_ref:HISTORY})),full_ref:HISTORY}:null);
  offer('background_jobs',full.background_jobs);
  offer('budget',full.budget);
  offer('recovery_clock',full.recovery_clock?{...fields(full.recovery_clock,['steps','executions','rejections']),recent_rejections:(full.recovery_clock.recent_rejections??[]).slice(-2).map(r=>({...r,reason:clip(r.reason??'',180)}))}:null);
  const planner=full.semantic_planner,route=planner?.active_route;
  offer('semantic_planner',planner?{...fields(planner,['enabled','phase','pending']),last_error:clip(planner.last_error??'',220),
    active_route:route?{...fields(route,['id','executions']),hypothesis:clip(route.hypothesis??'',180),mechanism:clip(route.mechanism??'',220),
      target:clip(route.target??'',100),next_steps:(route.steps??[]).slice(0,2).map(x=>clip(x,160)),progress_signal:clip(route.progress_signal??'',180),abandon_when:clip(route.abandon_when??'',180)}:null,
    alternatives:(planner.alternatives??[]).slice(0,4).map(r=>fields(r,['id','status','suitability'])),full_ref:HISTORY}:null);
  offer('monitor',full.monitor?{...fields(full.monitor,['verdict','evidence_ids','control_ids']),reason:clip(full.monitor.reason??'',220),next_check:clip(full.monitor.next_check??'',240),full_ref:HISTORY}:null);
  offer('notices',(full.notices??[]).slice(-2).map(x=>clip(x,240)));
  offer('diagnostic_nudge',full.diagnostic_nudge);
  // Remembered interpretations are lower priority than observed results.
  for(const m of full.memories??[]){
    const view={...fields(m,['id','kind','status','applicability','evidence_ids']),conclusion:clip(m.conclusion??'',160),condition:clip(m.condition??'',120),next_step:clip(m.next_step??'',120),partial:true,full_ref:`kz_history id=${m.id}`};
    const previous=result.memories;
    result.memories=[...previous,view];result.memory_action_contract.visible_ids=result.memories.map(m=>m.id);
    if(size(result)>maxChars){result.memories=previous;result.memory_action_contract.visible_ids=previous.map(m=>m.id);break;}
  }
  if(full.memory_action_contract)offer('memory_action_contract',{required:full.memory_action_contract.required,visible_ids:result.memories.map(m=>m.id),
    instruction:full.memory_action_contract.required?'Review applicable conditions before a gated action. Full contracts and exact arguments: '+HISTORY:'Use ordinary native tools. A changed condition permits new evidence; do not duplicate a finished action.',
    evidence_reference_rule:'Any real task-local E ID may be cited. Historical evidence alone does not prove current state.'});
  for(const field of ['facts','analysis_and_conclusions'])for(const item of (full.structured?.[field]??[]).slice(-3)){
    if(!offer('structured',{...result.structured,[field]:[...result.structured[field],note(item)]}))break;
  }
  result.memory_action_contract.visible_ids=result.memories.map(m=>m.id);
  result.memory_budget.omitted_count=(full.memories?.length??0)-result.memories.length;
  return result;
}

export function buildContext(task, policy, maxChars = 24000, reserve = 8000) {
  const s = task.state;
  // Repeated identical observations must not evict the last distinct result.
  // Compare full values before clipping, and keep changed-state checks separate.
  const retained=Object.values(s.evidence).sort((a,b)=>Number(b.id.slice(1))-Number(a.id.slice(1))),distinct=[],seen=new Set();
  for(const row of retained){
    const identity=JSON.stringify([row.command,row.stdout,row.stderr,row.exitCode,row.complete,row.before,row.after]);
    if(seen.has(identity))continue;
    seen.add(identity);distinct.unshift(row);if(distinct.length===6)break;
  }
  // When only one distinct result remains retained, show the last two actual
  // receipts so their repetition is visible rather than inventing old context.
  const selected=distinct.length===1?retained.slice(0,2).reverse():distinct;
  const recent = selected.map(r => ({ id: r.id, command: clip(r.command,500), exitCode: r.exitCode, category: r.category, complete: r.complete,
    stdout: extractStream(r.stdout,r.category,1800), stderr: extractStream(r.stderr,r.category,1200), before: r.before, after: r.after, clean: r.clean, checkStatus: r.checkStatus, rawRef: r.rawRef,
    ...(r.shellStageReceipt?{shell_stages:stageReceiptView(r.shellStageReceipt)}:{}),
    ...(r.nativeToolError?{nativeToolError:true,commandExecuted:r.commandExecuted??null,status:'tool_error_observation_not_command_outcome'}:{}),
    ...(r.jobId?{jobId:r.jobId,jobStage:r.jobStage,jobStatus:r.jobStatus,launchEvidence:r.launchEvidence}: {}) }));
  const query = [s.taskGoal,policy.state.lastQuery,...recent.slice(-3).flatMap(r => [r.command,r.stderr,r.stdout])].join(' ');
  const recalled = task.memory.recall(query,s.scope,s.dependencies,task.config.recallLimit??4,s.urgent ?? []);
  const shown = [], omitted = [];
  for (const m of recalled) {
    const view = Object.fromEntries(['id','kind','conclusion','condition','operation','targets','next_step','evidence_ids','applicability','status','origin'].map(k => [k,m[k]]));
    if (JSON.stringify(view).length > reserve/4) {
      for(const field of ['conclusion','condition','operation','next_step'])view[field]=clip(String(view[field]??''),Math.floor(reserve/24));
      view.partial=true;view.full_ref=`kz_history id=${m.id}; read full conditional claim before relying on this excerpt`;
    }
    if (JSON.stringify([...shown,view]).length <= reserve) shown.push(view); else omitted.push(m.id);
  }
  s.visibleMemories = shown.map(x => x.id); s.visibleEvidence = recent.map(x => x.id);
  const reviewRequired=!task.planner.enabled&&!policy.state.advisory&&policy.state.active;
  const focus=task.goals.view().focus;
  policy.state.focus={goal:task.goals.state.active,targets:focus?.targets??policy.state.focus.targets??[]};
  let result = { task: { originalGoalRef: s.taskInstruction?.path??'original user task in DSH session; not duplicated here', canonicalInstruction:s.taskInstruction??null },
    semantic_planner: task.planner.view(),
    structured: structuredClone(task.context.state), subgoals: task.goals.view(),
    subgoal_controller:s.subgoalControl?{...s.subgoalControl,verification_candidates:s.subgoalControl.verification_candidates.map(({arguments:args,command,...rest})=>({...rest,command:clip(command,300),arguments_ref:rest.full_ref}))}:null,
    error_routes: { local: s.local, reconnaissance: task.config.reconnaissanceEnabled, critic: s.critic, backtracking:task.config.backtracking?'enabled':'frozen', checkpoints: s.checkpoints.map(x => ({ id:x.id,goals:x.goals })), rollback: s.pendingRollback },
    exploration: { active: policy.state.active, advisory: policy.state.advisory, episode:Object.fromEntries(['serial','executions','auxiliaryExecutions','rejections','cooldownRemaining','lastExit','trigger'].map(k=>[k,policy.state.episode[k]])), diagnostic:policy.state.diagnosticHint??null, negativeAnchors: policy.anchors(), results:resultViews(policy.explorationResults(s.scope,s.dependencies)), feedback: policy.state.lastFeedback,
      result_rule:'Statuses describe observed prediction matches under recorded conditions. They do not establish causality or task correctness. Reuse these observations when selecting the next probe, repair or verification.' },
    recovery_clock:{steps:task.clock.state.steps,executions:task.clock.state.executions,rejections:task.clock.state.rejections,recent_rejections:task.clock.state.controls.slice(-3).map(({id,kind,reason,clock})=>({id,kind,reason:clip(reason,500),clock})),instruction:'R records are rejected calls, not new environment results. They advance help scheduling, not failure memory.'},
    evidence: recent, completion:{status:s.completion?.status,gaps:(s.completion?.gaps??[]).filter(g=>g.status!=='closed').map(g=>({id:g.id,status:g.status,kind:g.kind,detail:clip(JSON.stringify(g.detail??''),600),next_step:g.next_step})),full_ref:'kz_history id=context'},
    monitor: s.monitor, advice:s.advice??null, notices: s.notices.slice(-4), delivery:s.delivery??null,budget:s.budgetView??null,
    background_jobs:{active_count:task.jobs.active().length,items:task.jobs.active().slice(-4).map(j=>({id:j.id,status:j.status,origin_call:j.call.callId,launch_evidence:j.launchEvidence})),instruction:'Use native job_output for output, not a duplicate launch. Running is not success; restored or incomplete output is unknown.'},
    diagnostic_nudge:task.advisory.state.diagnostics.length>=8?'Diagnosis has continued without file changes; this is not proof of failure. Name the remaining unknown, then choose a discriminating check or smallest justified repair.':null,
    memory_budget: { reserved_chars: reserve, omitted_ids: omitted }, memories: shown,
    memory_action_contract: { required:reviewRequired, visible_ids:s.visibleMemories,
      instruction:reviewRequired?'For gated actions, review applicability of matched memories and give exact native arguments via kz_strategy with execute:true to validate and execute in one tool call. Do not issue the same native command again after its receipt. Read-only reconnaissance and local corrections retain their exemptions. Native repairs need no orthogonality proof. Unchanged failed-command retry requires new related current-state support.':'No declaration is currently required (no active contract, or advisory mode). Use ordinary native tools directly; do not spend a separate request on an empty strategy declaration. Existing evidence remains relevant; host permissions and budgets still apply.',
      evidence_reference_rule:'Any real task-local E ID already observed may be cited, not only this display window. Archives are checked automatically; missing, foreign or future IDs are rejected. Historical evidence is not proof that the current state is unchanged.' } };
  result.structured.retired = result.structured.retired.slice(-2);
  result.displayOmissions={};
  result=fitContext(result,maxChars);
  const reserveUsed=JSON.stringify(result.memories).length;
  s.visibleMemories=result.memories.map(x=>x.id);
  s.visibleEvidence = [...new Set([...result.evidence.map(x => x.id),...(s.retrievedEvidence??[]).filter(id=>s.evidence[id])])];
  return { text: JSON.stringify(result), reserveUsed, result };
}
