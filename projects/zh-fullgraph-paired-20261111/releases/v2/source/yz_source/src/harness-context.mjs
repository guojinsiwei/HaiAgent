// Versioned, task-independent policies. Lexical relevance is a retrieval hint;
// it never establishes a memory's applicability or the truth of historical text.
import {words} from '../frozen-hld-v8/src/policy.mjs';

const copy=structuredClone;
const fields=['facts','unresolved_issues','incomplete_plans','analysis_and_conclusions'];
const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
function relevance(text,query) {
  const terms=words(query);
  return [...words(text)].filter(word=>terms.has(word)).length;
}
export function rankHarnessMemories(memories,policy,query,pinnedIds=[]) {
  const result=copy(memories);
  if(policy.memory==='native')return result;
  const pins=new Set(pinnedIds);
  const fixed=m=>pins.has(m.id)||!!m.disputed||/disputed/.test(m.status??'');
  const movable=result.map((m,index)=>({m,index,score:relevance(m.condition??'',query)}))
    .filter(({m})=>!fixed(m)).sort((a,b)=>b.score-a.score||a.index-b.index);
  let index=0;
  return result.map(m=>fixed(m)?m:movable[index++].m);
}
export function organizeHarnessInformation(structured,policy,query,currentFrame,routeEvidence=[]) {
  const result=copy(structured),protectedStructured={};
  if(policy.information==='native')return {structured:result,protectedStructured};
  const refs=new Set(routeEvidence);
  for(const field of fields) {
    const rows=result[field]??[];
    const protectedKeys=new Set(rows.filter(row=>row.frame_id===currentFrame||
      (row.evidence_ids??[]).some(id=>refs.has(id))).map(row=>JSON.stringify(row)));
    protectedStructured[field]=[...protectedKeys];
    result[field]=rows.map((row,index)=>({row,index,pinned:protectedKeys.has(JSON.stringify(row)),
      score:relevance(row.text??'',query)}))
      .sort((a,b)=>Number(a.pinned)-Number(b.pinned)||a.score-b.score||a.index-b.index).map(x=>x.row);
  }
  return {structured:result,protectedStructured};
}
export function harnessDecision(config,role,baselineMemories,candidateMemories,baselineStructured,candidate) {
  return {role,policy_id:config.policy_id,mode:config.mode,
    memory_changed:!same(baselineMemories,candidateMemories),
    information_changed:!same(baselineStructured,candidate.structured)||
      Object.values(candidate.protectedStructured).some(rows=>rows.length>0),
    candidate_memory_ids:candidateMemories.map(m=>m.id),
    causal_benefit_proven:false};
}
