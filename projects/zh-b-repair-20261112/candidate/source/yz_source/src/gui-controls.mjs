// HLD execution-control adaptation. Raw observations and model interpretations
// retain different provenance; this module cannot accept a completed task.
import {digest,words} from '../frozen-hld-v8/src/policy.mjs';
import {RecoveryClock} from '../frozen-hld-v8/src/recovery-clock.mjs';
import {validateActionPattern,matchActions} from './route-execution.mjs';
const copy=structuredClone;
const check=(ok,msg)=>{if(!ok)throw new Error(`GUI control: ${msg}`);};
const text=x=>typeof x==='string'&&x.trim().length>0&&x.length<=1600;
const id=x=>typeof x==='string'&&/^[A-Za-z][A-Za-z0-9_-]{0,63}$/.test(x)&&!['__proto__','constructor','prototype'].includes(x);
const list=(xs,max=16)=>Array.isArray(xs)&&xs.length<=max&&new Set(xs).size===xs.length;
const passive=new Set(['sleep','moveTo','moveRel','clipboard']);
const readOnly=new Set(['sleep','scroll','hscroll','vscroll','moveTo','moveRel']);
const frame=(c,fid=c.state.current)=>c.state.frames.find(f=>f.id===fid);
const pixels=(c,fid=c.state.current)=>{const f=frame(c,fid);return f?.pixel_sha256??f?.sha256;};
export const nativeKey=operations=>digest(operations.map(p=>{
  const fields={click:['x','y','clicks','interval','button'],doubleClick:['x','y','interval','button'],
    tripleClick:['x','y','interval','button'],rightClick:['x','y'],middleClick:['x','y'],
    moveTo:['x','y','duration'],moveRel:['xOffset','yOffset','duration'],dragTo:['x','y','duration','button'],
    dragRel:['xOffset','yOffset','duration','button'],scroll:['clicks','x','y'],hscroll:['clicks','x','y'],
    vscroll:['clicks','x','y'],sleep:['seconds'],press:['keys','presses','interval'],keyDown:['key'],keyUp:['key'],type:['message','interval'],clipboard:['text']}[p.op];
  if(!fields)return {op:p.op,args:p.args??[],kwargs:p.kwargs??{}};
  const args={...(p.kwargs??{})};for(const [i,v] of (p.args??[]).entries())args[fields[i]??`arg${i}`]=v;
  for(const k of ['interval','duration','_pause','pause'])delete args[k];
  if(p.op==='click'){args.clicks??=1;args.button??='left';}
  if(p.op==='press')args.presses??=1;
  return {op:p.op,args};
}));
const meaningful=e=>e?.action?.operations?.some(p=>!passive.has(p.op));
// A disabled task-memory arm can inspect archived observations and native
// receipts, but cannot retrieve accumulated model lessons or experiment reviews.
const rawArchiveEvidence=e=>({
  ...Object.fromEntries(['id','complete','executed','tool','callId','key','frame_ids','stdout','stderr',
    'receipt_status','image_identity_equal','visual_metrics'].filter(k=>e[k]!==undefined).map(k=>[k,copy(e[k])])),
  action:e.action?Object.fromEntries(['name','objective_command','operations'].filter(k=>e.action[k]!==undefined)
    .map(k=>[k,copy(e.action[k])])):null
});

export class GUIControls {
  constructor(taskId,saved=null) {
    check(!saved||saved.version===1&&saved.taskId===taskId,'incompatible checkpoint');
    this.state=copy(saved??{version:1,taskId,clock:null,serial:0,lastPlanned:0,sceneRevision:0,pixels:null,
      failures:{},retry:null,objects:{},bindings:{},disputes:{},goals:{},goalOrder:[],
      experiments:[],nextExperiment:1,activeExperiment:null,resultDecision:null,
      history:null,lastMetadata:null,events:[]});
    this.clock=new RecoveryClock(this.state.clock??undefined);
  }
  snapshot(){return copy({...this.state,clock:this.clock.state});}
  emit(type,data={}){this.state.events.push({type,...copy(data)});}
  drain(){return this.state.events.splice(0);}
  rejected(reason,proposal={},kind='proposal') {
    const call={name:'gui_control',callId:`R-call-${++this.state.serial}`,arguments:{command:JSON.stringify(proposal).slice(0,3000)}};
    const r=this.clock.rejected(call,reason,`gui:${this.state.sceneRevision}`,kind);
    this.emit('gui_control_rejected',{record:r,task_failure_proven:false});return r;
  }
  needsPlan(){return this.clock.state.consecutive>=3&&this.clock.state.steps-this.state.lastPlanned>=3;}
  planned(route=null) {
    this.state.lastPlanned=this.clock.state.steps;
    const e=this.state.activeExperiment;
    if(e&&route) {
      if(e.route_id&&e.route_id!==route)this.finishExperiment('unknown','route changed before probe resolution','controller',e.evidence_ids.at(-1)??null);
      else e.route_id=route;
    }
  }
  references(){return [...new Set([...(this.state.history?.evidence_ids??[]),
    ...(this.state.activeExperiment?.evidence_ids??[]),...(this.state.retry?.evidence_ids??[])])];}
  observed(c,row) {
    const s=this.state,now=pixels(c);
    if(s.pixels!==now){s.sceneRevision++;s.pixels=now;}
    if(!row)return;
    const operations=row.action.operations??[],mutating=operations.some(p=>!readOnly.has(p.op));
    // Unknown writes conservatively invalidate visible-object observations. A
    // later explicit re-observation can establish a new version, never old proof.
    if(mutating||row.image_identity_equal===false)for(const obj of Object.values(s.objects)) {
      if(obj.status==='observed'){obj.revision++;obj.status='needs_recheck';}
    }
    const key=nativeKey(operations),signature=`${s.sceneRevision}:${key}`;
    if(row.receipt_status==='failure'&&operations.length&&pixels(c,row.frame_ids[0])===now) {
      const old=s.failures[signature];
      s.failures[signature]={signature,key,evidence_id:row.id,pixels:now,revision:s.sceneRevision,
        retry_used:old?.retry_used??false,reason:'native execution failure with unchanged visible state'};
      const keys=Object.keys(s.failures);for(const k of keys.slice(0,-128))delete s.failures[k];
    }
    this.syncGoals();
    const e=s.activeExperiment;
    if(e&&row.action.experiment_id===e.id) {
      e.evidence_ids.push(row.id);
      const matched=matchActions(e,e.evidence_ids,c.state.evidence);
      // Failure receipts cannot prove a route was implemented, but can measure
      // whether a planned native call itself fails. Never treat that as GUI success.
      const attempted=e.measurement.kind==='receipt'&&e.action_pattern.length===1&&
        operations.some(op=>op.op===e.action_pattern[0].op&&
          (e.action_pattern[0].args===undefined||digest(op.args)===digest(e.action_pattern[0].args)));
      if(matched||attempted) {
        if(e.measurement.kind==='receipt') {
          const value=row.receipt_status;
          if(value!=='unknown')this.finishExperiment(value===e.measurement.supports?'supported':
            value===e.measurement.refutes?'refuted':'unknown',`native batch receipt: ${value}`,'native_receipt',row.id);
        } else if(e.measurement.kind==='pixel_change') {
          const value=row.visual_metrics?.changed_pixel_fraction;
          if(Number.isFinite(value))this.finishExperiment(value>=e.measurement.supports_gte?'supported':
            value<=e.measurement.refutes_lte?'refuted':'unknown',`changed_pixel_fraction=${value}`,'pixel_measurement',row.id);
        }
      }
      if(s.activeExperiment&&e.evidence_ids.length>=e.max_actions&&e.measurement.kind!=='visual')
        this.finishExperiment('unknown','measurement or contracted execution unavailable within window','controller',row.id);
    }
    if(row.action.result_decision)this.emit('exploration_followup_observed',{
      decision:row.action.result_decision,evidence_id:row.id,receipt_status:row.receipt_status,causal_benefit_proven:false});
  }
  before(c,operations) {
    if(!operations.length)return {allowed:false,reason:'No executable native GUI operation was proposed'};
    const latest=this.state.experiments.at(-1);
    if(latest&&!latest.followup_dispatched&&this.state.resultDecision?.result_id!==latest.id)
      return {allowed:false,reason:`Explain how ${latest.id} changes the next action with result_decision before dispatch.`};
    const f=this.state.failures[`${this.state.sceneRevision}:${nativeKey(operations)}`];
    if(f&&f.pixels===pixels(c)) {
      if(this.state.retry?.failure_id===f.evidence_id&&!f.retry_used)return {allowed:true,retry:f};
      return {allowed:false,reason:`Unchanged native failure ${f.evidence_id}: inspect or change the condition, or request one evidence-linked discriminating retry.`,evidence_id:f.evidence_id};
    }
    return {allowed:true};
  }
  dispatched(action,callId,decision) {
    this.clock.execution({callId});
    if(decision.retry){decision.retry.retry_used=true;action.retry_support=copy(this.state.retry);this.state.retry=null;}
    const e=this.state.activeExperiment;if(e)action.experiment_id=e.id;
    const goal=this.state.goalOrder.map(id=>this.state.goals[id]).find(g=>
      ['pending','needs_work','needs_recheck'].includes(g.status)&&g.depends_on.every(id=>this.state.goals[id].status==='observed'));
    if(goal){action.subgoal_id=goal.id;action.subgoal_revision=goal.revision;}
    if(this.state.resultDecision) {
      action.result_decision=copy(this.state.resultDecision);
      const result=this.state.experiments.find(x=>x.id===action.result_decision.result_id);
      if(result)result.followup_dispatched=true;
      this.emit('exploration_followup_dispatched',{decision:action.result_decision,callId});this.state.resultDecision=null;
    }
  }
  visualEvidence(value,c,supplied,{latest=true}={}) {
    const ids=value.evidence_ids,frames=value.frame_ids;
    check(list(ids,8)&&ids.length>0&&ids.every(eid=>supplied.evidence_ids.includes(eid)&&c.state.evidence[eid]?.executed),
      'need supplied executed E evidence');
    check(!latest||ids.includes(c.state.recent.at(-1)),'need latest executed E evidence');
    check(list(frames,20)&&frames.includes(c.state.current)&&frames.every(fid=>supplied.frame_ids.includes(fid)),
      'need supplied current screenshot');
    check(ids.every(eid=>c.state.evidence[eid].frame_ids.every(fid=>frames.includes(fid))),
      'need both screenshots for every cited transition');
    return ids;
  }
  bindMemory(item,objectIds,c) {
    check(list(objectIds,8)&&objectIds.every(x=>this.state.objects[x]?.status==='observed'&&
      this.state.objects[x].frame_id===c.state.current),'memory binding needs current observed GUI objects');
    this.state.bindings[item.id]={objects:Object.fromEntries(objectIds.map(x=>[x,this.state.objects[x].revision])),
      frame_id:c.state.current,pixels:pixels(c),source:'visual_model_interpretation'};
    const live=new Set(c.memory.state.items.map(m=>m.id));
    for(const mid of Object.keys(this.state.bindings))if(!live.has(mid))delete this.state.bindings[mid];
    for(const mid of Object.keys(this.state.disputes))if(!live.has(mid))delete this.state.disputes[mid];
  }
  memoryView(item,c) {
    const b=this.state.bindings[item.id],dispute=this.state.disputes[item.id];
    const current=b&&Object.keys(b.objects).length>0&&Object.entries(b.objects).every(([id,r])=>
      this.state.objects[id]?.status==='observed'&&this.state.objects[id].revision===r);
    return {...item,gui_binding:copy(b??null),disputed:copy(dispute??item.disputed),
      applicability:dispute?'disputed_claim_recheck_required':current?'gui_conditions_observed_model_judgment':'gui_conditions_changed_or_unknown_recheck_required'};
  }
  syncGoals() {
    const goals=this.state.goals;
    for(let n=0;n<this.state.goalOrder.length;n++)for(const g of Object.values(goals)) {
      if(g.status!=='observed')continue;
      const deps=g.depends_on.every(id=>goals[id]?.status==='observed'&&g.proof?.parents[id]===goals[id].revision);
      const objects=g.temporal_scope==='historical_event'||Object.entries(g.proof?.objects??{}).every(([id,r])=>
        this.state.objects[id]?.status==='observed'&&this.state.objects[id].revision===r);
      if(!deps||!objects){g.status='needs_recheck';g.proof=null;g.revision++;}
    }
  }
  finishExperiment(outcome,reason,source,evidenceId) {
    const e=this.state.activeExperiment;check(e,'no active experiment');
    const result={...copy(e),status:outcome,reason,source,result_evidence_id:evidenceId,
      conditions:{...copy(e.conditions),after_scene_revision:this.state.sceneRevision,after_pixels:this.state.pixels},
      semantic_verified:false,task_success:null,followup_dispatched:false};
    this.state.experiments.push(result);this.state.experiments=this.state.experiments.slice(-64);
    this.state.activeExperiment=null;this.emit('exploration_result',result);
  }
  update(value,c,supplied,role) {
    check(value&&typeof value==='object'&&!Array.isArray(value),'update object required');
    const keys=['objects','memory_bindings','memory_corrections','subgoals','goal_reviews','experiment','experiment_review','result_decision','retry'];
    check(Object.keys(value).every(k=>keys.includes(k))&&Object.keys(value).length>0,'unknown or empty update');
    check(JSON.stringify(value).length<=18000,'update too large');
    for(const key of ['objects','memory_bindings','memory_corrections','subgoals','goal_reviews'])
      if(value[key]!==undefined)check(Array.isArray(value[key])&&value[key].length<=16,`${key} needs at most 16 rows`);
    for(const obj of value.objects??[]) {
      check(id(obj.id)&&text(obj.label)&&text(obj.value)&&obj.frame_id===c.state.current,'invalid GUI object');
      check(supplied.frame_ids.includes(obj.frame_id),'object frame not supplied');
      const old=this.state.objects[obj.id],changed=old&&old.value!==obj.value;
      this.state.objects[obj.id]={...copy(obj),revision:(old?.revision??0)+(changed||!old?1:0),
        status:'observed',source:'visual_model_interpretation'};
    }
    check(Object.keys(this.state.objects).length<=128,'GUI object capacity reached; reuse stable IDs');
    for(const b of value.memory_bindings??[]) {
      const item=c.memory.state.items.find(m=>m.id===b.id);
      check(item&&supplied.memory_ids.includes(b.id),'memory must be supplied');
      this.visualEvidence(b,c,supplied);
      this.bindMemory(item,b.object_ids,c);
    }
    for(const correction of value.memory_corrections??[]) {
      check(list(correction.ids,4)&&correction.ids.length>0&&text(correction.reason),'invalid memory correction');
      const evidence=this.visualEvidence(correction,c,supplied);
      for(const mid of correction.ids) {
        const m=c.memory.state.items.find(m=>m.id===mid);
        check(m&&supplied.memory_ids.includes(mid),'unknown or unsupplied correction memory');
        check(evidence.some(eid=>Number(eid.slice(1))>Math.max(...m.evidence_ids.map(x=>Number(x.slice(1))))),'correction needs newer evidence');
        this.state.disputes[mid]={...copy(correction),status:'attributed_contradiction_requires_recheck',source:role};
        this.emit('gui_memory_disputed',{memory_id:mid,evidence_ids:evidence});
      }
    }
    for(const def of value.subgoals??[]) {
      check(/^S[1-9]\d*$/.test(def.id)&&text(def.description)&&text(def.expected),'invalid subgoal');
      check(list(def.depends_on)&&!def.depends_on.includes(def.id)&&list(def.object_ids,8)&&def.object_ids.length>0,
        'subgoal needs dependencies and GUI object IDs');
      check(def.object_ids.every(x=>this.state.objects[x]),'unknown subgoal object');
      check(list(def.obligation_ids)&&def.obligation_ids.length>0&&def.obligation_ids.every(x=>c.state.obligations.some(g=>g.id===x)),
        'subgoal must preserve known public obligations');
      check(['final_state','historical_event'].includes(def.temporal_scope),'subgoal temporal_scope required');
      const old=this.state.goals[def.id];
      this.state.goals[def.id]={...copy(def),revision:(old?.revision??0)+1,status:'pending',proof:null};
      if(!old)this.state.goalOrder.push(def.id);
    }
    check(this.state.goalOrder.length<=64,'subgoal capacity reached');
    const visited=new Set(),visiting=new Set(),visit=gid=>{
      check(this.state.goals[gid],'unknown subgoal prerequisite');check(!visiting.has(gid),'cyclic subgoal dependencies');
      if(visited.has(gid))return;visiting.add(gid);
      this.state.goals[gid].depends_on.forEach(visit);visiting.delete(gid);visited.add(gid);
    };
    this.state.goalOrder.forEach(visit);this.syncGoals();
    for(const review of value.goal_reviews??[]) {
      check(role==='monitor','goal observations belong to Monitor');
      const g=this.state.goals[review.id];check(g&&review.revision===g.revision&&text(review.reason),'stale or invalid subgoal review');
      check(['observed','needs_work','blocked'].includes(review.status),'invalid subgoal status');
      const evidence=this.visualEvidence(review,c,supplied);
      if(review.status==='observed') {
        check(evidence.some(eid=>c.state.evidence[eid].receipt_status!=='failure'&&meaningful(c.state.evidence[eid])),
          'waiting or failed actions cannot witness subgoal completion');
        check(evidence.some(eid=>c.state.evidence[eid].action.subgoal_id===g.id&&
          c.state.evidence[eid].action.subgoal_revision===g.revision),'subgoal needs action evidence bound to its current revision');
        check(g.depends_on.every(x=>this.state.goals[x].status==='observed'),'subgoal prerequisites unresolved');
        check(g.object_ids.every(x=>this.state.objects[x]?.status==='observed'&&this.state.objects[x].frame_id===c.state.current),
          'subgoal objects need current re-observation');
      }
      g.revision++;g.status=review.status;g.reason=review.reason;
      g.proof=review.status==='observed'?{evidence_ids:evidence,frame_ids:review.frame_ids,
        objects:Object.fromEntries(g.object_ids.map(x=>[x,this.state.objects[x].revision])),
        parents:Object.fromEntries(g.depends_on.map(x=>[x,this.state.goals[x].revision])),source:'monitor_model_judgment',task_success:null}:null;
      this.emit('gui_subgoal_reviewed',{id:g.id,revision:g.revision,status:g.status,proof:g.proof});this.syncGoals();
    }
    if(value.experiment) {
      const e=value.experiment;check(!this.state.activeExperiment,'finish active experiment before another');
      check(text(e.hypothesis)&&text(e.supports)&&text(e.refutes),'experiment needs hypothesis and discriminating predictions');
      validateActionPattern(e.action_pattern);
      check(Number.isInteger(e.max_actions)&&e.max_actions>=1&&e.max_actions<=6,'experiment window must be 1-6');
      check(!e.goal_id||this.state.goals[e.goal_id],'unknown experiment goal');
      const m=e.measurement;check(m&&['visual','receipt','pixel_change'].includes(m.kind),'unknown measurement');
      if(m.kind==='receipt')check(['success','failure'].includes(m.supports)&&['success','failure'].includes(m.refutes)&&m.supports!==m.refutes,'receipt predictions must differ');
      if(m.kind==='pixel_change')check(Number.isFinite(m.supports_gte)&&Number.isFinite(m.refutes_lte)&&
        m.refutes_lte>=0&&m.supports_gte<=1&&m.refutes_lte<m.supports_gte,'pixel measurement thresholds must separate outcomes');
      this.state.activeExperiment={...copy(e),id:`X${this.state.nextExperiment++}`,created_frame:c.state.current,evidence_ids:[],
        route_id:role==='planner'?null:c.planner.state.active,
        conditions:{frame_id:c.state.current,before_scene_revision:this.state.sceneRevision,pixels:pixels(c),
          object_versions:Object.fromEntries(Object.values(this.state.objects).map(o=>[o.id,{revision:o.revision,status:o.status}]))}};
      this.emit('exploration_probe_planned',this.state.activeExperiment);
    }
    if(value.experiment_review) {
      const r=value.experiment_review,e=this.state.activeExperiment;
      check(role==='monitor'&&e?.measurement.kind==='visual'&&r.id===e.id&&text(r.reason),'invalid visual probe review');
      check(['supported','refuted','unknown','pending'].includes(r.outcome),'invalid probe outcome');
      const ids=this.visualEvidence(r,c,supplied);
      check(ids.every(x=>e.evidence_ids.includes(x)),'probe evidence belongs to another attempt');
      if(['supported','refuted'].includes(r.outcome))check(matchActions(e,ids,c.state.evidence),'probe lacks contracted native actions');
      if(r.outcome!=='pending')this.finishExperiment(r.outcome,r.reason,'monitor_model_judgment',ids.at(-1));
      else if(e.evidence_ids.length>=e.max_actions)this.finishExperiment('unknown','visual observation window exhausted','controller',ids.at(-1));
    }
    if(value.result_decision) {
      const d=value.result_decision,e=this.state.experiments.at(-1);
      check(e&&!e.followup_dispatched&&d.result_id===e.id&&['repair','verify','revise','retest','defer'].includes(d.action)&&text(d.reason),
        'result_decision needs latest unconsumed X result, action and reason');
      this.state.resultDecision=copy(d);
    }
    if(value.retry) {
      const r=value.retry,f=Object.values(this.state.failures).find(x=>x.evidence_id===r.failure_id&&x.revision===this.state.sceneRevision);
      check(f&&!f.retry_used&&text(r.reason),'retry needs current native failure and unused allowance');
      const ids=this.visualEvidence(r,c,supplied);
      check(ids.some(eid=>Number(eid.slice(1))>Number(f.evidence_id.slice(1))&&
        meaningful(c.state.evidence[eid])&&c.state.evidence[eid].receipt_status!=='failure'),'retry needs a newer nonfailed inspection');
      this.state.retry=copy(r);
    }
    this.syncGoals();this.state.lastMetadata={frame_id:c.state.current,role,keys:Object.keys(value)};
  }
  unavailable(c) {
    const e=this.state.activeExperiment;
    if(e?.measurement.kind==='visual'&&e.evidence_ids.length>=e.max_actions)
      this.finishExperiment('unknown','visual assessment unavailable at observation limit','controller',e.evidence_ids.at(-1));
  }
  history(request,c) {
    check(request&&typeof request==='object','history request required');
    const offset=request.offset??0,limit=request.limit??3000;
    check(Number.isSafeInteger(offset)&&offset>=0&&Number.isSafeInteger(limit)&&limit>=1&&limit<=6000,'invalid history page');
    const rawOnly=c.taskMemoryEnabled===false;
    let value,refs=[];
    if(request.id) {
      const eid=request.id;
      check(typeof eid==='string'&&/^(?:[EFMSX][0-9]+|T[0-9]+_[0-9]+)$/.test(eid),'invalid archive ID');
      check(!rawOnly||/^(?:[EF][0-9]+|T[0-9]+_[0-9]+)$/.test(eid),
        'task memory disabled: history permits only raw E/F/T observations');
      value=c.state.evidence[eid]??c.memory.state.items.find(x=>x.id===eid)??this.state.goals[eid]??
        this.state.experiments.find(x=>x.id===eid)??c.state.frames.find(x=>x.id===eid);
      check(value,'unknown task-local history ID');
      if(rawOnly&&c.state.evidence[eid])value=rawArchiveEvidence(value);
      refs=c.state.evidence[eid]?[eid]:value.evidence_ids??[];
    } else {
      check(text(request.query),'history needs id or literal query');
      value=Object.values(c.state.evidence).map(x=>rawOnly?rawArchiveEvidence(x):x)
        .filter(x=>JSON.stringify(x).toLowerCase().includes(request.query.toLowerCase()))
        .map(x=>({id:x.id,frame_ids:x.frame_ids,operation:x.action?.objective_command??x.action?.arguments?.command}));
    }
    const serialized=JSON.stringify(value),reply={request:copy(request),text:serialized.slice(offset,offset+limit),
      total_chars:serialized.length,next_offset:offset+limit<serialized.length?offset+limit:null,
      evidence_ids:refs.slice(-4),frame_ids:request.id&&/^(F\d+|T\d+_\d+)$/.test(request.id)?[request.id]:[],
      partial:offset>0||offset+limit<serialized.length,
      source:rawOnly?'same_task_raw_archive':'same_task_archive',historical:true};
    this.state.history=reply;this.emit('gui_history_retrieved',{request,partial:reply.partial});return reply;
  }
  view(c) {
    this.syncGoals();
    const ready=this.state.goalOrder.filter(id=>{const g=this.state.goals[id];return ['pending','needs_work','needs_recheck'].includes(g.status)&&g.depends_on.every(x=>this.state.goals[x].status==='observed');});
    const live=this.state.goalOrder.filter(id=>!['observed','blocked'].includes(this.state.goals[id].status));
    const objectIds=new Set([...live.slice(0,4).flatMap(id=>this.state.goals[id].object_ids),
      ...Object.keys(this.state.objects).slice(-12)]);
    const goals=Object.fromEntries(this.state.goalOrder.map(id=>{
      const g=this.state.goals[id];return [id,{...copy(g),description:g.description.slice(0,300),expected:g.expected.slice(0,300),
        ...(g.proof?{proof:{evidence_ids:g.proof.evidence_ids,source:g.proof.source,task_success:null}}:{})}];
    }));
    const query=words([c.instruction,c.planner.active()?.hypothesis,this.state.goals[ready[0]]?.description].join(' '));
    const ranked=this.state.experiments.map((e,i)=>({e,i,score:
      (e.goal_id&&e.goal_id===ready[0]?100:0)+[...words(`${e.hypothesis} ${e.supports} ${e.refutes}`)].filter(w=>query.has(w)).length}));
    const selected=new Set([...ranked.filter(x=>x.score>0).sort((a,b)=>b.score-a.score||b.i-a.i).slice(0,2),
      ...ranked.slice(-2)].map(x=>x.i));
    const experiments=(c.taskMemoryEnabled===false?[]:ranked.filter(x=>selected.has(x.i))).map(({e})=>({...copy(e),
      applicability:e.conditions?.after_scene_revision===this.state.sceneRevision&&e.conditions?.after_pixels===pixels(c)?
        'same_observed_screen_external_state_unverified':'historical_conditions_recheck_required'}));
    const latest=this.state.experiments.at(-1);
    const currentResult=c.taskMemoryEnabled===false&&latest?.followup_dispatched===false?
      Object.fromEntries(['id','status','reason','source','result_evidence_id','evidence_ids','followup_dispatched']
        .filter(k=>latest[k]!==undefined).map(k=>[k,copy(latest[k])])):null;
    return {enabled:true,recovery:copy({...this.clock.state,seen:undefined,controls:this.clock.state.controls.slice(-4)}),
      objects:Object.fromEntries([...objectIds].map(id=>[id,copy(this.state.objects[id])])),
      object_catalog:Object.values(this.state.objects).map(o=>({id:o.id,label:o.label.slice(0,120),revision:o.revision,status:o.status})),
      subgoals:{goals,ready,active:ready[0]??null,plan_needed:!this.state.goalOrder.length,
        semantics:'process observations only; independent Critic decides completion'},
      experiments,active_experiment:copy(this.state.activeExperiment),
      ...(c.taskMemoryEnabled===false?{current_result:currentResult}:{}),
      result_decision:copy(this.state.resultDecision),history:copy(c.taskMemoryEnabled===false&&
        this.state.history?.source!=='same_task_raw_archive'?null:this.state.history),
      failed_actions:Object.values(this.state.failures).filter(f=>f.revision===this.state.sceneRevision).slice(-4),
      last_metadata:copy(this.state.lastMetadata),assessment_source:'attributed_visual_model_judgments_except_native_receipts_and_pixel_measurements'};
  }
}
