// Model-visible boundary for the without_local ablation. Raw observations,
// current execution state and independently published cross-task experience
// remain available; archived interpretations cannot substitute for TaskMemory.
import {SEMANTIC_TRACE_RULES} from './prompts.mjs';
import {CONTEXT_RULES} from './gui-context.mjs';

const copy=structuredClone;
const pick=(value,keys)=>Object.fromEntries(keys.filter(k=>value?.[k]!==undefined).map(k=>[k,copy(value[k])]));
const planKeys=['id','hypothesis','mechanism','target','steps','progress_signal','abandon_when','executions'];
export function currentSemantic(view,frame) {
  return {...pick(view,['current_frame_id','converted_frame_id','pending_count','pending_evidence_ids','history_complete']),
    status:view?.current?.frame_id===frame?'fresh':'unavailable',
    current:view?.current?.frame_id===frame?copy(view.current):null,
    records:[],segments:[],retrieved_segments:[],retrieval_method:'disabled_by_without_local'};
}
export function emptyLocalArchive() {
  return {facts:[],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[],
    archive_counts:{facts:0,unresolved_issues:0,incomplete_plans:0,analysis_and_conclusions:0},
    retrieval:'disabled_by_without_local'};
}
export function projectTaskLocalPayload(payload,controller) {
  if(controller.taskMemoryEnabled!==false)return payload;
  const p=copy(payload),frame=controller.state.current;
  p.task_memory_enabled=false;p.local_experience_policy='current_context_only_v1';
  if('memory' in p)p.memory=[];
  for(const key of ['diagnosis','recent_route_feedback','memory_action_contract'])delete p[key];
  if(p.planner) {
    p.planner=pick(p.planner,['enabled','phase','pending','last_error']);
    p.planner.active_route=controller.planner.active()?pick(controller.planner.active(),planKeys):null;
  }
  // Planner protocol evaluates every supplied retained route: retain only the
  // currently executing plan. No old scores, retired routes or fallback pool.
  if('retained_routes' in p)p.retained_routes=controller.planner.active()?[pick(controller.planner.active(),planKeys)]:[];
  if(p.semantic_trace)p.semantic_trace=currentSemantic(p.semantic_trace,frame);
  if(p.structured_context)p.structured_context=emptyLocalArchive();
  if(p.context_management)p.context_management.history='raw execution context only; no experience recall';
  if(p.memory_budget)p.memory_budget={...p.memory_budget,used_chars:2,omitted_ids:[]};
  if(p.feedback)p.feedback=p.feedback.map(row=>pick(row,
    ['role','step','verdict','reason','evidence_ids','changed_conditions','latest_action','completion_candidate']));
  // Keep an active recovery/verification contract; historical completed route
  // experiments and their model conclusions must not be recalled as lessons.
  if(p.route_execution)p.route_execution=pick(p.route_execution,['enabled','active','last_decision','pending']);
  if(p.hld_controls) {
    p.hld_controls.experiments=[];
    if(p.hld_controls.history?.source!=='same_task_raw_archive')p.hld_controls.history=null;
  }
  return p;
}

export function localOnlyPrompt(system,role) {
  let result=system.replace(SEMANTIC_TRACE_RULES,'').replace(CONTEXT_RULES,'');
  result=result.replace(/memories:\[\{kind:"finding\|blocker\|procedure"[\s\S]*?evidence_ids:\["E1"\]\}\]/g,'memories:[]')
    .replace(/memory_bindings:\[\{[\s\S]*?Disputed memories cannot justify apply\/justified_retry; recheck or choose another\./g,'')
    .replace('Report contradictions in remembered conditions.','Report the latest interaction outcome.')
    .replace(/Before reusing a memory,[\s\S]*?Planning has no permission to erase memories\./g,'')
    .replace('including for memories.','for supplied observations.')
    .replace('supplied screenshots, executed-action receipts and attributed task-local memories.','supplied screenshots and executed-action receipts.')
    .replace('Memories and role judgments are conditional guidance.','Role judgments are conditional guidance.')
    .replace('Record only reusable conditional lessons; omit routine clock/cursor changes from memory.','Do not produce reusable conditional lessons; return memories:[]; report only current interaction feedback.');
  return result+'\nWITHOUT_LOCAL: Use the current task, current plan, screenshots and raw interaction feedback. '+
    'Historical semantic summaries, inactive routes, stored diagnoses and task-local experience retrieval are unavailable. '+
    'Do not generate or request local memories or archived route evaluations. '+
    (role==='converter'?'Convert only the supplied raw batch using the required output schema; its records are archived for audit and never recalled in this arm. ':'Do not request historical segment summaries. ')+
    (role==='monitor'?'Return memories:[]; retain latest_action and current feedback. ':'')+
    (role==='planner'?'Evaluate only the supplied active plan and newly proposed routes; memory_review and memory_use must be empty. ':'')+
    'hld_controls.current_result, when present, is the latest unconsumed interaction feedback; submit its result_decision before the next action. '+
    'History requests accept only raw E/F/T observations or literal raw-action searches; M/S/X experience lookup is disabled. '+
    'Any separately supplied published cross-task experiences retain their own applicability rules.';
}
