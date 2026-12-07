// GUI adaptation of frozen HLD v8's evidence-linked StructuredContext and
// reserved-memory display policy. Never send terminal-only buildContext stubs.
import {StructuredContext} from '../frozen-hld-v8/src/structured-context.mjs';
import {words} from '../frozen-hld-v8/src/policy.mjs';

const copy=structuredClone;
const size=x=>JSON.stringify(x).length;
const fields=['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'];
export const CONTEXT_RULES=`The task-local structured context replaces the growing raw action transcript.
memory is a reserved region of retrieved conditional experiences. Check condition and applicability
against the CURRENT screenshot before reuse. Historical facts and unknowns are attributed to their
original frame/E observation; they do not prove current state or completion. display omissions
affect this request only. Full executed evidence remains in the controller archive and relevant
history is retrieved automatically. Do not invent a history tool or repeat a write to recreate evidence.
Follow the active route and pending recovery/verification requirements. The full original task and
acceptance checklist remain authoritative. A successful dispatch does not establish task success.`;

export function contextLimits(value={}) {
  const result={maxChars:value.maxChars??24000,memoryChars:value.memoryChars??8000};
  if(!Number.isSafeInteger(result.maxChars)||!Number.isSafeInteger(result.memoryChars)||
      result.memoryChars<512||result.maxChars-result.memoryChars<4000)
    throw new Error('context requires an integer memory reserve >=512 and working region >=4000 characters');
  return result;
}

// Whole conditional records only: truncating a condition can reverse its meaning.
export function reserveMemories(recalled,reserve) {
  const shown=[],omitted=[];
  for(const m of recalled) {
    const view=Object.fromEntries(['id','kind','conclusion','condition','operation','next_step','targets',
      'evidence_ids','support','applicability','status','claim_type','expected_basis','origin','disputed','gui_binding']
      .filter(k=>m[k]!==undefined).map(k=>[k,copy(m[k])]));
    if(size([...shown,view])<=reserve)shown.push(view);else omitted.push(m.id);
  }
  return {shown,omitted,usedChars:size(shown),reservedChars:reserve};
}

export class GUIContext {
  constructor(taskId,saved=null) {
    if(saved&&(saved.version!==1||saved.taskId!==taskId))throw new Error('incompatible GUI context archive');
    this.state=copy(saved??{version:1,taskId,structured:null,seen:[]});
    this.context=new StructuredContext(this.state.structured);
  }
  snapshot(){return copy({...this.state,structured:this.context.state});}
  recallTransitions(controller,query) {
    const terms=words(query),recent=new Set(controller.state.recent.slice(-3));
    return Object.values(controller.state.evidence).filter(e=>!recent.has(e.id)).map(e=>({id:e.id,
      score:[...words([e.action?.objective_command,e.action?.arguments?.command,e.action?.description,e.stdout,e.stderr].join(' '))]
        .filter(w=>terms.has(w)).length})).filter(e=>e.score>0)
      .sort((a,b)=>b.score-a.score||Number(b.id.slice(1))-Number(a.id.slice(1))).slice(0,2).map(e=>e.id);
  }
  // Called after successfully validated role outputs. The frozen validator checks
  // real E references. Text remains a model interpretation, never system truth.
  capture(controller,role) {
    const seen=new Set(this.state.seen),update={};
    const add=(field,key,text,refs,frame,source)=>{
      if(seen.has(key)||!refs.length)return;
      (update[field]??=[]).push({text:`[${key}] ${text}`,evidence_ids:refs,frame_id:frame,
        source,temporal_scope:'historical',interpretation:true});seen.add(key);
    };
    if(role==='converter')for(const r of controller.semantic.state.records) {
      for(const [field,notes] of [['facts',r.observed_changes],['unresolved_issues',r.unknowns]])
        notes.forEach((text,i)=>add(field,`${r.evidence_id}/${field}/${i}`,text,[r.evidence_id],r.after_frame_id,'converter'));
      add('analysis_and_conclusions',`${r.evidence_id}/operation`,r.operation,[r.evidence_id],r.after_frame_id,'converter');
    }
    if(role==='planner') {
      const r=controller.planner.active();
      if(r)add('incomplete_plans',`${r.id}/${controller.state.step}`,JSON.stringify({hypothesis:r.hypothesis,
        mechanism:r.mechanism,steps:r.steps}),r.evidence_ids.filter(id=>controller.state.evidence[id]),
        controller.state.current,'planner');
    }
    if(role==='monitor') {
      const r=controller.state.feedback.at(-1);
      if(r?.role==='monitor')add('analysis_and_conclusions',`monitor/${controller.state.step}`,
        r.reason,r.evidence_ids,controller.state.current,'monitor');
    }
    this.context.update(update,controller.state.evidence);
    this.state.seen=[...seen];
  }
  view(query,currentFrame) {
    const terms=words(query),result={};
    for(const f of fields) {
      const all=this.context.state[f];
      const scored=all.map((item,index)=>({item,index,score:[...words(item.text)].filter(w=>terms.has(w)).length}));
      const selected=new Set([...scored.filter(x=>x.score>0).sort((a,b)=>b.score-a.score||b.index-a.index).slice(0,2),
        ...scored.slice(-2)].map(x=>x.index));
      result[f]=scored.filter(x=>selected.has(x.index)).map(({item})=>({...copy(item),
        current_frame_match:item.frame_id===currentFrame}));
    }
    return {...result,archive_counts:Object.fromEntries(fields.map(f=>[f,this.context.state[f].length])),
      historical_unknowns_rule:'An old unknown is not an active blocker. Use current pending recovery and goal_issues.',
      retrieval:'HLD lexical overlap plus recent records; no extra model request'};
  }
}

export function solverContext(payload,structured,selection,limits,protectedStructured={}) {
  const p=copy(payload);
  p.memory=selection.shown;
  p.structured_context=copy(structured);
  p.memory_budget={reserved_chars:limits.memoryChars,used_chars:selection.usedChars,
    omitted_ids:selection.omitted,whole_records:true};
  p.memory_action_contract={visible_ids:p.memory.map(m=>m.id),
    route_bindings:copy(p.planner.active_route?.memory_use??[]),
    rule:'Check the original condition against the current UI. A route binding records a planning decision, not proof an action used or benefited from a memory. Never rely on an omitted record.'};
  p.planner.full_ref='controller.json/planner; archive reference, no callable GUI tool';
  // The active route is already in planner. All routes remain available to Planner.
  delete p.retained_routes;
  // Duplicate transition/action records in visual are already in evidence.
  p.visual={...p.visual,transitions:p.visual.transitions.map(t=>({id:t.id,before:t.before,after:t.after}))};
  p.context_management={version:1,mode:'hld_gui',working_target_chars:limits.maxChars-limits.memoryChars,
    target_chars:limits.maxChars,unit:'JSON UTF-16 characters; images and system prompt excluded',
    omitted:{},soft_overflow:false,history:'full executed transitions archived; bounded automatic retrieval'};
  const working=()=>{const {memory,...rest}=p;return size(rest);};
  const over=()=>working()>limits.maxChars-limits.memoryChars;
  const omit=(key,n)=>p.context_management.omitted[key]=(p.context_management.omitted[key]??0)+n;
  const trim=(array,key,keep=0)=>{while(over()&&array?.length>keep){array.shift();omit(key,1);}};
  // Trim presentation only, never mutate the archive, original task, conditions,
  // checklist, active plan, verification check or pending recovery instructions.
  trim(p.feedback,'feedback');
  for(const f of fields) {
    const pinned=new Set(protectedStructured?.[f]??[]),rows=p.structured_context[f];
    if(!pinned.size)trim(rows,f);
    else while(over()) {
      const index=rows?.findIndex(row=>!pinned.has(JSON.stringify(row)))??-1;
      if(index<0)break;
      rows.splice(index,1);omit(f,1);
    }
  }
  for(const f of ['records','segments','retrieved_segments'])trim(p.semantic_trace?.[f],`semantic_trace.${f}`);
  // Other semantic view versions expose recent_transitions/recent_segments.
  for(const f of ['recent_transitions','recent_segments'])trim(p.semantic_trace?.[f],`semantic_trace.${f}`);
  // A retained protected interpretation must keep its already-supplied source
  // rows. This only prevents pruning; it never fabricates or retrieves evidence.
  const protectedEvidence=fields.flatMap(f=>{
    const protectedKeys=new Set(protectedStructured?.[f]??[]);
    return (p.structured_context[f]??[]).filter(row=>protectedKeys.has(JSON.stringify(row)))
      .flatMap(row=>row.evidence_ids??[]).filter(id=>Object.hasOwn(p.evidence,id));
  });
  const pinned=new Set([...p.memory.flatMap(m=>m.evidence_ids),...protectedEvidence,payload.latest_transition_id,
    ...(p.hld_controls?.history?.evidence_ids??[]),...(p.hld_controls?.active_experiment?.evidence_ids??[]),
    ...(p.route_execution?.active?.contract?.baseline_evidence_ids??[]),
    ...(p.route_execution?.active?.evidence_ids??[]),
    ...Object.keys(p.evidence).slice(-1),...(p.recovery_items??[]).map(r=>r.evidence_id)]);
  for(const id of Object.keys(p.evidence))if(over()&&!pinned.has(id)){delete p.evidence[id];omit('evidence',1);}
  // Unavoidable mandatory text overflow is visible and audited, never a task stop.
  p.context_management.soft_overflow=over();
  return p;
}
