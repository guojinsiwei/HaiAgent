import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {bindingCorrection,applyBindingCorrection} from '../src/verification-binding.mjs';
import {requirementCatalog} from '../src/public-contract.mjs';
import {reviewCoverage,closureValid} from '../src/review-policy.mjs';

// Recorded third review of the paired-ten merger candidate. The fixture retains
// the exact cited texts and bindings; no executable from the trial is invoked.
const fixture=JSON.parse(readFileSync(new URL('fixtures/merger-critic-bindings.json',import.meta.url)));
const catalog=fixture.verdict.requirement_refs.map((id,i)=>({id,quote:fixture.verdict.requirements[i]}));
const propose=({verdict,receipts,open_gaps})=>bindingCorrection(verdict,receipts,catalog,open_gaps);

test('E17/E18 isolates the exact excess citations in the historical verdict',()=>{
  const {verdict,receipts,open_gaps}=fixture;
  const proposal=propose(fixture);
  // The newer catalog also extracts a field-mapping rule. Never apply the old
  // six-requirement verdict to this seven-requirement review.
  const current=requirementCatalog(fixture.public_task,{includeProse:true});
  assert.ok(current.some(q=>q.quote.includes('Map fields with different names')));
  assert.equal(bindingCorrection(verdict,receipts,current,open_gaps),null);
  assert.deepEqual(proposal,{corrections:[
    {kind:'requirement',id:'Q6',evidence_ids:['E17']},
    {kind:'gap',id:'Gap-1',evidence_ids:['E17']}
  ]});
  assert.deepEqual(reviewCoverage(verdict,receipts,fixture.public_task,catalog).missing,['Q6']);
  const reply={decision:'confirm',corrections:proposal.corrections.map(row=>({...row,
    reason:row.kind==='requirement'?'E17 parsed both submitted formats and verified schema and values.':
      'E17 verified conflict object values and priority for each conflict observed in the public data.'}))};
  const result=applyBindingCorrection(verdict,proposal,reply);
  assert.equal(reviewCoverage(result,receipts,fixture.public_task,catalog).valid,true);
  assert.equal(closureValid(open_gaps[0],result.gap_updates[0],receipts,{E17:true}),true);
  assert.deepEqual(verdict.requirement_evidence.at(-1).evidence_ids,['E17','E18']);
  assert.deepEqual(result.gap_updates[1],verdict.gap_updates[1]);
  // E17 reports the real dataset. A Critic who still needs the synthetic
  // absent-source case must be able to reject the entire correction.
  assert.equal(applyBindingCorrection(verdict,proposal,{decision:'decline'}),null);
  for(const mutation of [
    r=>r.corrections.pop(),
    r=>r.corrections[1].evidence_ids.push('E18'),
    r=>r.corrections[1].reason='E18 also confirms the original claim',
    r=>r.corrections[1].reason='confirm',
    r=>r.corrections[1].reason=verdict.gap_updates[0].reason,
    r=>r.corrections[0].status='closed',
    r=>r.requirements=[]
  ]) {
    const changed=structuredClone(reply);
    mutation(changed);
    assert.equal(applyBindingCorrection(verdict,proposal,changed),null);
  }
});

test('missing, failed, stale, ambiguous and unsupported evidence cannot be fixed by pruning IDs',()=>{
  for(const mutation of [
    f=>f.verdict.decision='revise',
    f=>f.verdict.requirement_evidence.at(-1).evidence_ids.push('E999'),
    f=>f.receipts[1].passed=false,
    f=>f.receipts[1].reused_current_receipt=true,
    f=>f.receipts[0].check_available=false,
    f=>f.receipts[0].execution_identity.exact_command=false,
    f=>f.receipts[0].basis.level='consistency_only',
    f=>f.receipts[1].requirement_quotes=[],
    f=>f.receipts[0].requirement_quotes=f.receipts[0].requirement_quotes.slice(0,-1),
    f=>f.receipts[0].gap_ids=[],
    f=>f.open_gaps[0].evidence_ids.push('E17'),
    f=>f.verdict.gap_updates[1].status='open',
    f=>f.verdict.requirement_evidence.at(-1).evidence_ids=['E17'], // gap-only mismatch
    f=>f.verdict.requirement_evidence.pop(),
    f=>f.verdict.requirement_evidence.forEach(m=>{
      if(m.requirement_ref!=='Q6')m.evidence_ids=m.evidence_ids.filter(id=>id!=='E18');
    })
  ]) {
    const changed=structuredClone(fixture);
    mutation(changed);
    assert.equal(propose(changed),null);
  }
});
