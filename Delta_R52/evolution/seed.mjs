import {readFileSync,writeFileSync} from 'node:fs';
import {fit} from '../../Delta_R5/evolution/fit.mjs';
import {digest} from '../src/policy.mjs';

import {scan,transition} from '../src/route-probes.mjs';
// Use only independent development episodes for the normal reading span.
// Equal weight per task, even when different historical policies ran it.
const pilot=readFileSync(new URL('../records/windows.jsonl',import.meta.url),'utf8').trim().split('\n')
  .map(s=>JSON.parse(s)).filter(r=>r.group==='pilot');
const samples=new Map(),seen=new Set();
for(const t of pilot){
  if(!/^(appworld|swegym):/.test(t.task) || seen.has(t.journal))throw Error('unexpected training data');
  seen.add(t.journal);
  const rows=[];
  for(const e of t.events){
    if(e.k==='completion')break;
    if(e.k==='select'||e.k==='unavailable')rows.length=0;
    if(e.k!=='obs')continue;
    const r=e.feature,tail=scan(rows);
    if(transition(r) && tail.length>=2 && r.before && tail.at(-1).after===r.before){
      if(!samples.has(t.task))samples.set(t.task,[]);
      samples.get(t.task).push(tail.length);
    }
    rows.push(r);
  }
}
const quantile=(arr,q)=>[...arr].sort((a,b)=>a-b)[Math.ceil(arr.length*q)-1];
const lengths=[...samples.values()].map(x=>quantile(x,0.75));
if(lengths.length<5)throw Error('not enough independent development tasks');
const inspection={min:4,max:10,span:Math.min(10,Math.max(4,1+quantile(lengths,.75)))};
writeFileSync(new URL('../records/fit.json',import.meta.url),JSON.stringify({episodes:pilot.length,
  tasks:new Set(pilot.map(t=>t.task)).size,contributing:lengths.length,samples:Object.fromEntries(samples),
  trainDigests:pilot.map(x=>x.journal).sort(),inspection},null,2)+'\n');
const train=JSON.parse(readFileSync(new URL('../../Delta_R5/records/forks.json',import.meta.url)));
const parent=fit(train).policy;
const spec={version:3,parent:parent.id,rule:parent.rule,block:4,inspection};
const policy={...spec,id:digest(spec)};
writeFileSync(new URL('../src/route-policy.mjs',import.meta.url),
  '// Reproduce with node evolution/seed.mjs\nexport const policy=Object.freeze('+JSON.stringify(policy)+');\n');
console.log(policy);
