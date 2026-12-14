import {ambiguousPresenceMarker} from './public-contract.mjs';

const list=Array.isArray;
const text=value=>typeof value==='string' && Boolean(value.trim());
const unique=values=>new Set(values).size===values.length;

function fresh(receipt) {
  return text(receipt?.evidence_id) && receipt.check_available===true && receipt.passed===true &&
    receipt.reused_current_receipt===false && receipt.observation_complete===true &&
    receipt.command_execution==='succeeded' && receipt.exitCode===0 &&
    receipt.execution_identity?.exact_command===true && receipt.evidence_validity==='valid_check_receipt' &&
    receipt.basis?.traceable===true && receipt.basis.level==='attributed_correctness_basis' &&
    list(receipt.harness_diagnostic) && !receipt.harness_diagnostic.length &&
    list(receipt.requirement_quotes) && receipt.requirement_quotes.length>0 &&
    list(receipt.gap_ids) && list(receipt.assertions) && receipt.assertions.every(a=>a?.status==='met' && text(a.text));
}

// Preserve every original requirement and closure. Only consider removing an
// extra citation when that same receipt legitimately supports another row.
export function bindingCorrection(verdict,receipts,catalog,openGaps) {
  if(verdict?.decision!=='accept' || verdict.counterexample || verdict.new_gaps?.length ||
     !list(verdict.gaps) || verdict.gaps.length || !list(verdict.checks) || verdict.checks.length ||
     !list(receipts) || !receipts.length || !receipts.every(fresh) || !list(openGaps) ||
     !list(catalog) || !catalog.length)return null;
  const byId=new Map(receipts.map(r=>[r.evidence_id,r]));
  if(byId.size!==receipts.length || !unique(catalog.map(q=>q.id)) || !unique(catalog.map(q=>q.quote)) ||
     !unique(openGaps.map(g=>g.id)) || !list(verdict.requirements) || verdict.requirements.length!==catalog.length ||
     !catalog.every(q=>verdict.requirements.includes(q.quote)))return null;

  const mappings=verdict.requirement_evidence, updates=verdict.gap_updates;
  if(!list(mappings) || mappings.length!==catalog.length || !list(updates) || updates.length!==openGaps.length)return null;
  const changes=[],used=new Set(),extraneous=new Set();
  function inspect(kind,id,row,bound) {
    if(!text(row?.reason) || !list(row.evidence_ids) || !row.evidence_ids.length || !unique(row.evidence_ids))return false;
    const keep=[];
    for(const ref of row.evidence_ids) {
      const receipt=byId.get(ref);
      if(!receipt)return false;
      if(bound(receipt)) {
        keep.push(ref);
        used.add(ref);
      }else extraneous.add(ref);
    }
    if(!keep.length)return false;
    if(keep.length!==row.evidence_ids.length)changes.push({kind,id,evidence_ids:keep});
    return true;
  }
  for(const {id,quote} of catalog) {
    const row=mappings.find(m=>m?.requirement_ref===id && m.requirement_quote===quote);
    if(!inspect('requirement',id,row,r=>r.requirement_quotes?.includes(quote)))return null;
    if(row.evidence_ids.some(ref=>{
      const r=byId.get(ref);
      return r.requirement_quotes.includes(quote) && r.assertions.some(a=>ambiguousPresenceMarker(quote,a.text));
    }))return null;
  }
  // A gap-only disagreement can conceal an untested behavior even when its
  // labels look consistent. Keep it on the ordinary independent review path.
  if(!changes.length)return null;
  for(const gap of openGaps) {
    const row=updates.find(u=>u?.gap_id===gap.id);
    if(row?.status!=='closed' || !catalog.some(q=>q.quote===gap.requirement_quote) ||
       !inspect('gap',gap.id,row,r=>r.gap_ids?.includes(gap.id)))return null;
    for(const ref of row.evidence_ids) {
      const r=byId.get(ref);
      if(gap.evidence_ids?.includes(ref) || r.gap_ids?.includes(gap.id) &&
         (!r.requirement_quotes.includes(gap.requirement_quote) ||
          r.assertions.some(a=>ambiguousPresenceMarker(gap.requirement_quote,a.text))))return null;
    }
  }
  return changes.length && [...extraneous].every(ref=>used.has(ref))?{corrections:changes}:null;
}

// A reply can decline the whole proposal. It cannot change the verdict, the
// referenced requirements, a gap's status, or evidence for an unaffected row.
export function applyBindingCorrection(verdict,suggestion,reply) {
  if(!suggestion?.corrections?.length || reply?.decision!=='confirm' || !list(reply.corrections) ||
     reply.corrections.length!==suggestion.corrections.length ||
     Object.keys(reply).some(k=>!['decision','corrections'].includes(k)))return null;
  const copy=structuredClone(verdict);
  for(const proposal of suggestion.corrections) {
    const {kind,id,evidence_ids:ids}=proposal;
    const answer=reply.corrections.find(r=>r?.kind===kind && r.id===id);
    if(!answer || Object.keys(answer).some(k=>!['kind','id','evidence_ids','reason'].includes(k)) ||
       !list(answer.evidence_ids) || answer.evidence_ids.length!==ids.length ||
       !ids.every((ref,i)=>ref===answer.evidence_ids[i]) || !text(answer.reason))return null;
    const row=kind==='requirement'?copy.requirement_evidence.find(m=>m.requirement_ref===id):
      copy.gap_updates.find(m=>m.gap_id===id);
    const reason=answer.reason.trim(),cited=reason.match(/\bE\d+\b/g)??[];
    if(!row || reason===row.reason.trim() || !ids.every(ref=>cited.includes(ref)) ||
       cited.some(ref=>!ids.includes(ref)) || !/[\p{L}]{3,}/u.test(reason.replace(/\bE\d+\b/g,'')))return null;
    row.evidence_ids=[...ids];
    row.reason=reason;
  }
  return copy;
}
