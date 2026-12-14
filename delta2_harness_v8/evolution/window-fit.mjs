import {readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import {summarizeWindow} from '../src/window-signals.mjs';
import {parsePolicy} from '../src/evolved-policy.mjs';

const source='038c54606e059f3f1eb819d2b5fece16b30d6c80f9850e0203eaf8d40312f011';

export function developmentWindows(allowed) {
  const bytes=readFileSync(new URL('../verification/native-fit.json',import.meta.url));
  assert.equal(createHash('sha256').update(bytes).digest('hex'),source);
  const data=JSON.parse(bytes);
  assert.ok(data.length===18 && data.every(t=>t.split==='fit' && allowed.includes(t.task)));
  return data;
}

// Future actions supply weak training labels only. No resolver, command,
// route name, verifier reward or test task enters a predicate.
export function labelWindow({x,y}) {
  if(y.length<4)return null;
  if(y.some(r=>r[1] || r[6]))return false;
  const past=new Set(x.filter(r=>r[5]).map(r=>r[5]));
  return y.filter(r=>r[3]).length>=4 || y.filter(r=>r[0] && r[2]).length>=2 ||
    y.filter(r=>past.has(r[5])).length>=2;
}

export function fitWindows(policy,traces) {
  const rows=traces.flatMap(t=>t.windows.filter(w=>!w.progress).map(w=>({
    task:t.task,...summarizeWindow(w.x),label:labelWindow(w)
  }))).filter(r=>r.label!==null);
  const counts=new Map();
  for(const r of rows)counts.set(r.task,1+(counts.get(r.task)??0));
  const rules=[...policy.rules],edits=[];
  for(const feature of ['windowReads','windowFailures']) {
    // A single pair cannot define a policy. Downweight prolific tasks and
    // shrink tiny samples toward zero. Prefer a stricter cut at equal gain.
    let best;
    for(const threshold of [...new Set(rows.map(r=>Math.min(12,r[feature])))].sort((a,b)=>b-a)) {
      if(threshold<2)continue;
      const hit=rows.filter(r=>r[feature]>=threshold);
      const support=new Set(hit.filter(r=>r.label).map(r=>r.task)).size;
      const gain=hit.reduce((sum,r)=>sum+(r.label?1:-1)/Math.max(4,counts.get(r.task)),0);
      const positives=hit.filter(r=>r.label).length;
      if(support<2 || positives*2<=hit.length || gain<=(best?.gain??0))continue;
      best={threshold,gain,support,positives,matched:hit.length};
    }
    if(!best || rules.length>=8)continue;
    const rule={action:'contrast',when:[{feature:'history',op:'lte',value:0},
      {feature:'periodic',op:'gte',value:1},{feature,op:'gte',value:best.threshold}]};
    edits.push({kind:'insert',index:rules.length,after:rule,...best});
    rules.push(rule);
  }
  return {policy:parsePolicy({...policy,rules}),edits,source};
}
