import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {requirementCatalog,normalizeCritic,criterionContext,CONTRACT_GUIDANCE,CRITIC_V4} from '../src/public-contract.mjs';
import {preflightChecks} from '../src/review-policy.mjs';
import {requirementCatalog as previousCatalog,CONTRACT_GUIDANCE as oldGuidance,CRITIC_V4 as oldCritic} from '../../HLD_v7_iteration/src/public-contract.mjs';
import {preflightChecks as previousPreflight} from '../../HLD_v7_iteration/src/review-policy.mjs';

const fixture=JSON.parse(await readFile(new URL('fixtures/sparql-first-plan.json',import.meta.url),'utf8'));

test('the first SPARQL review now discovers the three public predicates and rejects the historical misattribution before registering a gap',()=>{
  const {task,plan}=fixture;
  const old=previousCatalog(task,{includeProse:true}),catalog=requirementCatalog(task,{includeProse:true});
  assert.deepEqual(catalog.slice(0,old.length),old);
  assert.deepEqual(catalog.filter(q=>q.criterion_number).map(q=>q.criterion_number),['1','2','3']);
  assert.equal(previousPreflight(plan,{publicTask:task}).ok,true);
  const replay=preflightChecks(normalizeCritic(plan,catalog),{publicTask:task,catalog});
  assert.equal(replay.ok,false);
  assert.match(replay.errors[0],/condition 2.*Q5.*at least one department/su);
  assert.throws(()=>normalizeCritic({new_gaps:plan.new_gaps},catalog,'verdict'),/condition 2/u);
});

for(const [title,condition] of [
  ['different witnesses allowed','Among all their devices, at least one records data.'],
  ['same witness required','That same device records data.'],
])test(title+' retains its exact source and permits independently grounded checks',()=>{
  const task=`Meet all of the following conditions:\n  1. They own at least one portable device.\n  2. ${condition}`;
  const catalog=requirementCatalog(task,{includeProse:true});
  const [first,second]=catalog.filter(q=>q.criterion_number);
  const plan={decision:'revise',reason_kind:'missing_information',checks:[],gaps:[],
    next_step:'Compare a split-witness input with a single-witness input.',
    new_gaps:[{obligation_id:'binding',requirement_ref:second.id,requirement_refs:[first.id,second.id],
      detail:'Conditions 1 and 2 bind device properties. Exercise both arrangements.'}]};
  assert.ok(second.quote.endsWith(condition));
  assert.equal(preflightChecks(normalizeCritic(plan,catalog),{publicTask:task,catalog}).ok,true);
  plan.new_gaps[0].requirement_refs=[second.id];
  assert.equal(preflightChecks(normalizeCritic(plan,catalog),{publicTask:task,catalog}).ok,false);
});

test('wrapped predicates retain the public quotation; fenced and example lists do not create numbered obligations',()=>{
  const task=['## Requirements','1. An accepted value spans','   both public lines.','2. Keep the order.',
    '# Example','Meet these criteria:','1. Sample data only.','','# Other','```md','## Requirements','1. Fake.','```'].join('\n');
  for(const includeProse of [true,false]) {
    const numbered=requirementCatalog(task,{includeProse}).filter(q=>q.criterion_number)
      .sort((a,b)=>Number(a.criterion_number)-Number(b.criterion_number));
    assert.deepEqual(numbered.map(q=>q.quote),['1. An accepted value spans\n   both public lines.','2. Keep the order.']);
    assert.ok(numbered.every(q=>task.includes(q.quote)));
  }
  assert.equal(criterionContext(requirementCatalog('Save a JSON file.')),null);
  assert.deepEqual(Object.keys(criterionContext(requirementCatalog(task))),['citation_rule']);
  assert.match(criterionContext(requirementCatalog(fixture.task)).scope_check,/two different entities.*one entity/su);
  assert.equal(CONTRACT_GUIDANCE,oldGuidance);
  assert.equal(CRITIC_V4,oldCritic);
});
