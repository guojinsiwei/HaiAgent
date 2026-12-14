import {ACTIONS, FEATURES, parsePolicy, decide, resolveAction} from '../src/evolved-policy.mjs';

const fields=Object.keys(FEATURES);
// Looking up a new file cannot justify an intervention by itself.
const positiveSignals=new Set(['windowReads','windowFailures','failures','reinspections','edits','checks','progress','refuted']);
const matches=(x,p)=>p.op==='gte' ? x[p.feature]>=p.value : x[p.feature]<=p.value;
const predicate=(feature,op,value)=>({feature,op,value});

// At most one vote per task. Replaying an identical receipt, even a thousand
// times, cannot increase that task's vote or dilute its other observations.
function observations(parent,samples) {
  const unique=new Map();
  for (const {task,features,preferred,weight=1} of samples) {
    if (typeof task!=='string' || !task.trim() || task!==task.trim() ||
        !features || typeof features!=='object' || Array.isArray(features) ||
        Object.keys(features).some(k=>!Object.hasOwn(FEATURES,k)) ||
        !ACTIONS.includes(preferred) || !Number.isFinite(weight) || weight<0)
      throw Error('Invalid exploration feedback');
    const x={};
    for (const k of fields) {
      const v=Object.hasOwn(features,k) ? features[k] : 0;
      if (!Number.isSafeInteger(v) || v<0 || v>FEATURES[k]) throw Error('Invalid feature '+k);
      x[k]=v;
    }
    if (!weight) continue;
    const key=JSON.stringify([task,x,preferred]);
    if (!unique.has(key) || unique.get(key).weight<weight)
      unique.set(key,{task,x,preferred,weight,...decide(parent,x)});
  }
  const rows=[...unique.keys()].sort().map(key=>unique.get(key));
  const totals=new Map();
  for (const row of rows) totals.set(row.task,(totals.get(row.task)??0)+row.weight);
  for (const row of rows) {
    if (!Number.isFinite(totals.get(row.task))) throw Error('Task weight overflow');
    row.weight/=totals.get(row.task);
  }
  return rows;
}

// Only cut at observed values. Absence of a signal can distinguish two
// contexts but cannot by itself justify a new intervention.
function splits(rows) {
  const tests=[];
  for (const k of fields) {
    if (k==='history') continue;
    const values=[...new Set(rows.map(r=>r.x[k]))].sort((a,b)=>a-b);
    for (const v of values.slice().reverse()) if (v>0) tests.push(predicate(k,'gte',v));
    for (const v of values.slice(0,-1)) tests.push(predicate(k,'lte',v));
  }
  return tests;
}

function grounded(when,action,history) {
  const positive=when.filter(p=>p.op==='gte' && p.value>0);
  if (action==='revisit' && !positive.some(p=>p.feature==='alternatives')) return false;
  return history ? positive.some(p=>p.feature==='repeats' && p.value>=2)
    : positive.some(p=>positiveSignals.has(p.feature));
}

/** One reversible edit per generation. Admission requires separate trials. */
export function propose(input,samples) {
  const parent=parsePolicy(input);
  const rows=observations(parent,samples);
  const rules=parent.rules;
  let best;
  function consider(kind,index,after,branch) {
    const next=rules.slice();
    next.splice(index,kind==='insert'?0:1,...(after?[after]:[]));
    // Use the actual interpreter. Matching an antecedent need not change
    // behavior when progress, abandonment or lack of alternatives protects it.
    const changed=[];
    for (const row of branch) {
      const action=decide({rules:next},row.x).action;
      if (action===row.action) continue;
      // Never trade a conflicting observation for many easy duplicates.
      if (action!==resolveAction(row.preferred,row.x)) return;
      changed.push(row);
    }
    const support=new Set(changed.map(r=>r.task)).size;
    if (support<2) return;
    const gain=changed.reduce((sum,r)=>sum+r.weight,0);
    const before=kind==='insert'?null:rules[index];
    const complexity=(after?.when.length??0)-(before?.when.length??0);
    if (best && (gain<best.gain || (gain===best.gain &&
        (support<best.support || (support===best.support && complexity>=best.complexity))))) return;
    best={kind,index,before,after,support,corrected:changed.length,gain,complexity,next};
  }
  for (const history of [0,1]) {
    const branch=rows.filter(row=>row.x.history===history);
    if (new Set(branch.filter(r=>r.action!==resolveAction(r.preferred,r.x)).map(r=>r.task)).size<2) continue;
    const tests=splits(branch);
    // Preserve the order of existing exceptions. Adjusting an observed cut
    // in place avoids accumulating nested copies of the same decision.
    for (const [index,rule] of rules.entries()) {
      if (!rule.when.some(p=>p.feature==='history' && matches({history},p))) continue;
      const covered=branch.filter(r=>r.ruleIndex===index);
      if (covered.length>=2) {
        consider('delete',index,null,branch);
        const action=covered[0].preferred;
        if (action!==rule.action && grounded(rule.when,action,history))
          consider('replace',index,{when:rule.when,action},branch);
      }
      for (const test of tests) {
        const when=rule.when.slice();
        const i=when.findIndex(p=>p.feature===test.feature);
        if (i<0 && when.length<3 && covered.length>=2) when.push(test);
        else if (i>=0 && when[i].op===test.op && when[i].value!==test.value) when[i]=test;
        else continue;
        if (!grounded(when,rule.action,history)) continue;
        consider('replace',index,{when,action:rule.action},branch);
      }
    }
    if (rules.length>=8) continue;
    const guard=history?predicate('history','gte',1):predicate('history','lte',0);
    function insert(parts,covered) {
      if (covered.length<2) return;
      const action=covered[0].preferred,when=[guard,...parts];
      if (!grounded(when,action,history) || covered.some(r=>r.preferred!==action)) return;
      const changed=covered.filter(r=>r.action!==resolveAction(action,r.x));
      if (changed.length<2 || (best && changed.reduce((sum,r)=>sum+r.weight,0)<best.gain)) return;
      const index=changed.reduce((idx,r)=>r.ruleIndex<0?idx:Math.min(idx,r.ruleIndex),rules.length);
      consider('insert',index,{when,action},covered);
    }
    for (const [i,first] of tests.entries()) {
      const hit=branch.filter(r=>matches(r.x,first));
      if (hit.length<2) continue;
      insert([first],hit);
      for (let j=i+1;j<tests.length;j++) {
        const second=tests[j];
        if (first.feature!==second.feature)
          insert([first,second],hit.filter(r=>matches(r.x,second)));
      }
    }
  }
  if (!best) return {policy:parent,edits:[]};
  const {complexity,next,...edit}=best;
  return {policy:parsePolicy({...parent,rules:next}),edits:[edit]};
}
