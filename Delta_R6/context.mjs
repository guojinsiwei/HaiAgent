// Same transformation on a reconstructed R5.2 fork and inside a live R6 solver.
// No textual fields, identifiers, grades or post-decision observations enter the policy.
export function contextOf(taskModel, route, receipts) {
  if(!Array.isArray(taskModel?.unknowns)||!Array.isArray(route?.steps)||
     !Number.isFinite(route?.evaluation?.suitability)||!Array.isArray(route.evidence_ids)||
     !Array.isArray(receipts)||!receipts.length) return {};
  const tools=new Set(receipts.map(x=>x.tool));
  const search=tools.has('glob')||tools.has('grep'), direct=tools.has('read')||tools.has('bash');
  const n=taskModel.unknowns.length;
  const grounded=new Set(route.evidence_ids);
  return {
    uncertainty:n<=2?'few':n===3?'several':'many',
    steps:route.steps.length<=4?'short':'long',
    coverage:receipts.every(x=>grounded.has(x.id))?'all':'subset',
    confidence:route.evaluation.suitability>=0.92?'high':'low',
    inspection:search?(direct?'mixed':'search'):'direct',
    lookup:tools.has('grep')?'targeted':'broad',
    quality:receipts.every(r=>r.complete&&!r.error&&!r.nativeToolError)?'complete':'partial'
  };
}
export function r6Choose(rules,domain,state,context) {
  const rule=rules.find(r=>r.domain===domain&&r.state===state&&
    Object.keys(r.when).length===1&&Object.entries(r.when).every(([k,v])=>context[k]===v));
  return rule?.action??'native';
}
