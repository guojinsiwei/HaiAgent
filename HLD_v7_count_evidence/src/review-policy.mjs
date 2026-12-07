import {maskedStages} from './commands.mjs';
import {ambiguousPresenceMarker,criterionCitationError,requirementCatalog} from './public-contract.mjs';
import {verificationMatches} from './verification-identity.mjs';

const text=x=>typeof x==='string'&&x.trim().length>0;
const strings=x=>Array.isArray(x)&&x.every(text);

// This validates attribution and traceability, not domain truth or authorship.
export function checkBasis(check,{publicTask='',evidence={},goals}={}) {
  const p=check.provenance??{},sources=Array.isArray(p.sources)?p.sources:[];
  const grounded=sources.length>0&&sources.every(s=>text(s.quote)&&(s.kind==='task'
    ?publicTask.includes(s.quote)
    :s.kind==='evidence'&&['stdout','stderr'].includes(s.field)&&evidence[s.evidence_id]?.complete===true&&
      !evidence[s.evidence_id]?.nativeToolError&&typeof evidence[s.evidence_id]?.[s.field]==='string'&&evidence[s.evidence_id][s.field].includes(s.quote)));
  const sourceKind=['public_spec','provided_test','independent_derivation'].includes(p.kind);
  const explained=text(p.author)&&text(p.expected_rule)&&text(p.independence);
  const ruleTrace=p.kind==='independent_derivation'?text(p.derivation):sources.some(s=>s.quote?.includes(p.expected_rule));
  // A registered check's own success marker alone cannot supply its independent
  // expected result. The check can still pass for the behavior it actually tested.
  const onlyLocalMarkers=grounded && !!goals && sources.every(s=>{
    if(s.kind!=='evidence'||s.field!=='stdout')return false;
    const row=evidence[s.evidence_id];
    return Object.values(goals.state.items).some(item=>[item,...(item.history??[])].some(revision=>{
      const check=revision.definition?.verification;
      return check?.stdout_contains.some(marker=>marker.includes(s.quote.trim())) && verificationMatches(check.arguments,row);
    }));
  });
  return {kind:p.kind??'unknown',author:p.author??'unknown',expected_rule:p.expected_rule??null,
    sources,independence:p.independence??null,derivation:p.derivation??null,
    traceable:!!(grounded&&explained&&ruleTrace),
    level:sourceKind&&grounded&&explained&&ruleTrace&&!onlyLocalMarkers?'attributed_correctness_basis':'consistency_only',
    ...(onlyLocalMarkers?{limitation:'All cited sources are output markers from registered local checks.'}:{}),
    caveat:'Source references are checked; model-attributed independence and domain correctness are not machine-proven.'};
}

export function preflightChecks(plan,context) {
  if(!Array.isArray(plan.checks)||plan.checks.length>2)return {ok:false,kind:'repair_check',errors:['checks must be an array of at most two public checks']};
  if(Array.isArray(plan.new_gaps) && plan.new_gaps.length) {
    const catalog=context?.catalog??requirementCatalog(context?.publicTask??'',{includeProse:true});
    const error=criterionCitationError(plan.new_gaps,catalog);
    if(error)return {ok:false,kind:'repair_check',errors:[error]};
  }
  if(!plan.checks.length) {
    const known=new Set((context?.existingGaps??[]).map(g=>g.id));
    const concern=(Array.isArray(plan.gaps)&&plan.gaps.some(text))||
      (plan.gap_updates??[]).some(g=>known.has(g.gap_id)&&text(g.detail)&&g.status!=='closed')||
      (plan.new_gaps??[]).some(g=>text(g.obligation_id)&&text(g.detail)&&text(g.requirement_quote)&&context?.publicTask?.includes(g.requirement_quote));
    const valid=plan.decision==='revise'&&['missing_information','missing_capability','repair_check','repair_implementation'].includes(plan.reason_kind)&&text(plan.next_step)&&concern;
    return {ok:valid,kind:valid?plan.reason_kind:'repair_check',needsInformation:valid,
      errors:valid?[]:['A no-check revision needs reason_kind, a concrete gap and next_step.']};
  }
  const errors=[];
  for(const [i,c] of plan.checks.entries()) {
    const command=c?.arguments?.command;
    if(!text(command)||/^(true|echo|printf|:)\b/u.test(command.trim())||maskedStages(command??'')||/\b(?:bash|sh)\s+-[a-z]*c\b/u.test(command??''))
      errors.push(`check ${i}: use a direct command with attributable exit status; prepare a script with assertions separately, not heredoc/pipeline/masked stages`);
    if(!strings(c?.stdout_contains))errors.push(`check ${i}: stdout_contains must contain exact strings, or [] for silent assertions`);
    if(!strings(c?.gap_ids??[])||!strings(c?.requirement_quotes)||!c.requirement_quotes?.length||c.requirement_quotes.some(q=>!context.publicTask.includes(q)))
      errors.push(`check ${i}: identify exact public requirement quotes and the existing gap_ids this check tests`);
    if(c?.gap_refs!==undefined&&(!strings(c.gap_refs)||c.gap_refs.some(ref=>
      !(plan.gaps??[]).includes(ref)&&!(plan.new_gaps??[]).some(g=>g.detail===ref))))
      errors.push(`check ${i}: gap_refs must exactly name a gap introduced in this plan`);
    if(!text(c?.provenance?.author)||!text(c?.provenance?.kind)||!text(c?.provenance?.expected_rule))
      errors.push(`check ${i}: record checker author, expectation kind and expected_rule before execution`);
  }
  return {ok:!errors.length,kind:'repair_check',errors};
}

export function reviewCoverage(verdict,receipts,publicTask,catalog=requirementCatalog(publicTask,{includeProse:true})) {
  const requirements=Array.isArray(verdict.requirements)?verdict.requirements:[];
  const mappings=Array.isArray(verdict.requirement_evidence)?verdict.requirement_evidence:[];
  const covered=new Set(requirements.filter(requirement=>text(requirement)&&publicTask.includes(requirement)&&mappings.some(m=>
    m?.requirement_quote===requirement&&text(m.reason)&&Array.isArray(m.evidence_ids)&&m.evidence_ids.length>0&&
    m.evidence_ids.every(id=>receipts.some(r=>r.evidence_id===id&&r.passed&&r.requirement_quotes?.includes(requirement)&&
      !r.assertions?.some(a=>ambiguousPresenceMarker(requirement,a.text))&&r.basis?.level==='attributed_correctness_basis')))));
  const missing=catalog.filter(q=>!covered.has(q.quote)).map(q=>q.id);
  return {valid:catalog.length>0&&missing.length===0&&requirements.every(q=>covered.has(q)),missing};
}

export function coverageValid(verdict,receipts,publicTask,catalog) {
  return reviewCoverage(verdict,receipts,publicTask,catalog).valid;
}

export function closureValid(gap,update,receipts,evidence) {
  if(!text(update.reason)||!Array.isArray(update.evidence_ids)||!update.evidence_ids.length)return false;
  return update.evidence_ids.every(id=>{
    const r=receipts.find(r=>r.evidence_id===id);
    if(!r?.passed||!evidence[id]||!r.gap_ids?.includes(gap.id))return false;
    if(gap.requirement_quote&&!r.requirement_quotes?.includes(gap.requirement_quote))return false;
    // Repeating a self-authored checker cannot resolve an unverified premise.
    if(gap.proof_obligation==='correctness_basis'&&(r.basis?.level!=='attributed_correctness_basis'||r.reused_current_receipt||(gap.evidence_ids??[]).includes(id)))return false;
    return true;
  });
}
