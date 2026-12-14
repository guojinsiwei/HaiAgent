import {readFile,writeFile} from 'node:fs/promises';
import assert from 'node:assert/strict';
import {getEncoding} from 'js-tiktoken';
import {assessPolicy} from '../src/learning.mjs';
import {loadAdditional} from './additional.mjs';

const enc=getEncoding('cl100k_base'), price=s=>enc.encode(s,[],[]).length;
const report=JSON.parse(await readFile(new URL('../results/replay.json',import.meta.url),'utf8'));
const {runs}=await loadAdditional(), groups=Map.groupBy(runs,r=>r.benchmark+'/'+r.host);
const results={};
for (const [name,cases] of groups) {
  const first=cases[0],policy=report.candidates[first.trainingDomain+'-'+first.host];
  const evaluated=assessPolicy(policy,cases,null,price);
  const reference=report.totals['new/'+name];
  assert.equal(evaluated.candidateCost,reference.own.tokens);
  assert.equal(evaluated.comparisons.fold.cost,reference.fold.tokens);
  assert.equal(evaluated.comparisons.full.cost,reference.wire.tokens);
  results[name]={candidate:policy.id,tasks:cases.map(r=>r.taskId),...evaluated};
}
const url=new URL('../results/promotion.json',import.meta.url);
const text=JSON.stringify(results,null,2)+'\n';
if (process.argv.includes('--verify')) assert.equal(await readFile(url,'utf8'),text);
else await writeFile(url,text);
for (const [name,group] of Object.entries(results)) console.log(name,group.accepted,group.comparisons);
