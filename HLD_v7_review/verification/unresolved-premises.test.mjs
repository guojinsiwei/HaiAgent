import assert from 'node:assert/strict';
import test from 'node:test';
import {unresolvedPremises} from '../src/submission-review.mjs';

// The final review of repaired8 count-dataset-tokens, trial 8A798kQ. The
// original quote also names the tokenizer and output path; shorten it here.
const quote='Tell me how many deepseek tokens are there in the science domain of the ryanmarten/OpenThoughts-1k-sample dataset on huggingface.';
const catalog=[{id:'Q1',quote}];
const gap={id:'Gap-2',proof_obligation:'correctness_basis',requirement_quote:quote,
  detail:'The deepseek field-scope interpretation remains unverified.'};
const update={gap_id:'Gap-2',status:'open',evidence_ids:['E81'],
  reason:"E81 recomputes reasoning=63841, solution=15745, problem=976, reasoning+solution=79586, all three=80562 over the 26 science rows and confirms answer.txt=63841 matches only the reasoning-only interpretation. The README gives no tokenization guidance, so the field scope for 'deepseek tokens' remains an unverified assumption; this correctness_basis gap cannot be closed by self-consistent recomputation."};
const receipt={check_available:true,passed:true,observation_complete:true,gap_ids:['Gap-2'],
  evidence_id:'E81',requirement_quotes:[quote],stdout:'deepseek_reasoning      : 63841\ndeepseek_solution       : 15745\nproblem                 : 976\nreasoning+solution      : 79586\nproblem+reasoning+sol   : 80562\nanswer.txt: 63841\nPASS answer format and value\n',stderr:''};

test('the open scope dispute carries its public text, cited native values and Critic assessment verbatim',()=>{
  const [dispute]=unresolvedPremises([update],[gap],[receipt],catalog);
  assert.equal(dispute.requirement,quote);
  assert.equal(dispute.critic_assessment,update.reason);
  assert.deepEqual(dispute.observations,[{id:'E81',stdout_tail:receipt.stdout,stderr_tail:''}]);
});
test('unavailable, untargeted, unrelated and already-resolved observations cannot trigger a premise comparison',()=>{
  for(const change of [{passed:false},{check_available:false},{observation_complete:false},{gap_ids:[]},{evidence_id:'E80'},{requirement_quotes:[]}])
    assert.deepEqual(unresolvedPremises([update],[gap],[{...receipt,...change}],catalog),[]);
  assert.deepEqual(unresolvedPremises([{...update,status:'closed'}],[gap],[receipt],catalog),[]);
  assert.deepEqual(unresolvedPremises([update],[],[receipt],catalog),[]);
  assert.deepEqual(unresolvedPremises([update],[{...gap,proof_obligation:'behavior'}],[receipt],catalog),[]);
});
