// Task-local objective evidence routing. Retrieval never grants completion.
const terms=s=>new Set(String(s??'').toLowerCase().match(/[\p{L}\p{N}]{2,}/gu)??[]);
export function supportsFrame(state,eid,fid) {
  const e=state.evidence[eid];
  return !!e&&(e.frame_ids.includes(fid)||state.transientFrames.some(f=>f.id===fid&&f.evidence_id===eid));
}
export function validObservation(state,eid) {
  const e=state.evidence[eid],t=state.transitions.find(t=>t.id===eid);
  if(!e?.executed||!e.complete||!t||t.receipt.status==='failure')return false;
  if(e.action.inspection===true)return true;
  // A wait observes an earlier executed action; it does not itself prove success.
  const origin=state.evidence[e.observation_origin];
  return !!origin&&origin.action.inspection===true&&origin.executed&&origin.complete&&
    state.transitions.find(t=>t.id===origin.id)?.receipt.status!=='failure';
}
export function frameIsFresh(state,id) {
  const f=state.frames.find(f=>f.id===id);
  return !!f&&f.step>=(state.lastPotentialWriteStep??0);
}
export function selectedEvidence(state,semantic,limit=12) {
  const selected=new Set(state.requestedEvidence??[]);
  for(const binding of Object.values(state.goalEvidence??{}))
    for(const id of binding.frame_ids)if(binding.temporal_scope==='historical_event'||frameIsFresh(state,id))selected.add(id);
  // Search each obligation separately so a verbose goal cannot crowd out other goals.
  for(const goal of state.obligations.filter(g=>g.id!=='G0')) {
    const q=terms(goal.predicate+' '+(goal.evidence_requirement??''));
    const candidates=[...state.transientFrames.map(f=>({id:f.id,step:f.step,text:f.ocr_text})),
      ...(semantic?.records??[]).map(r=>({id:r.after_frame_id,step:Number(r.after_frame_id.slice(1)),
        text:[r.operation,...r.observed_changes].join(' ')}))];
    const ranked=candidates.map(f=>({...f,score:[...terms(f.text)].filter(t=>q.has(t)).length}))
      .filter(f=>f.step>0&&f.score>0).sort((a,b)=>b.score-a.score||b.step-a.step);
    for(const f of ranked.slice(0,2))selected.add(f.id);
  }
  return [...selected].slice(0,limit);
}
export function evidenceCatalog(state) {
  // Only observed IDs, commands and object links; no role verdict or success summary.
  return state.frames.filter(f=>f.step>0).map(f=>({id:f.id,step:f.step,
    evidence_ids:state.transitions.filter(t=>supportsFrame(state,t.id,f.id)).map(t=>t.id),
    goal_ids:Object.entries(state.goalEvidence??{}).filter(([,b])=>b.frame_ids.includes(f.id)).map(([id])=>id),
    fresh:frameIsFresh(state,f.id)}));
}
export function rememberAssessments(state,answer) {
  state.goalEvidence??={};
  for(const a of answer.assessments) {
    if(a.id==='G0')continue;
    if(a.status==='met')state.goalEvidence[a.id]={frame_ids:[...a.frame_ids],evidence_ids:[...a.evidence_ids],
      temporal_scope:state.obligations.find(g=>g.id===a.id)?.temporal_scope??'final_state',verified_at:state.step};
    else if(a.status==='unmet')delete state.goalEvidence[a.id];
  }
}
