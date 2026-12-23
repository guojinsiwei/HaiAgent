import {digest} from '../src/policy.mjs';
import {seed,space,parsePolicy} from '../src/exploration-policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {protocolId,workerId} from './protocol.mjs';

export const domains=['appworld','swegym'];
const unique=xs=>[...new Set(xs)];
const sum=xs=>xs.reduce((a,b)=>a+b,0);
function requireThat(condition,message) { if(!condition) throw Error(message); }

// Interleave groups rather than taking hundreds of nearly identical variants
// of one scenario or repository. Validation groups never enter a generation.
export function schedule(manifest,{rounds=2,perDomain=6,width=2}={}) {
  requireThat(manifest.version===1 && manifest.seed && [rounds,perDomain,width].every(Number.isSafeInteger) &&
    rounds>0 && perDomain>=3 && width>0 && width<=8,'Invalid training schedule');
  const groups=new Map(), ids=new Set();
  for(const t of manifest.tasks) {
    requireThat(domains.includes(t.benchmark) && t.sourceSplit==='train' && ['train','validation'].includes(t.split) &&
      typeof t.task==='string' && t.task.trim() && t.id===t.benchmark+':'+t.task &&
      t.group?.startsWith(t.benchmark+':') && !ids.has(t.id),'Unexpected task, duplicate or non-training split');
    requireThat(!groups.has(t.group)||groups.get(t.group)===t.split,'Group leakage');
    groups.set(t.group,t.split);
    ids.add(t.id);
  }
  function draw(domain,split,count) {
    const byGroup=new Map();
    const key=t=>digest([manifest.seed,t.id]);
    for(const t of manifest.tasks.filter(t=>t.benchmark===domain&&t.split===split)
        .sort((a,b)=>key(a).localeCompare(key(b)))) {
      if(!byGroup.has(t.group)) byGroup.set(t.group,[]);
      byGroup.get(t.group).push(t);
    }
    const rows=[];
    while(rows.length<count) {
      const start=rows.length;
      for(const q of byGroup.values()) if(q.length && rows.length<count) rows.push(q.shift());
      requireThat(rows.length>start,'Insufficient '+domain+' '+split+' tasks');
    }
    return rows;
  }
  const train=domains.map(d=>draw(d,'train',rounds*perDomain));
  return {manifestId:digest(manifest), source:workflowSourceIdentity().sourceHash,protocol:protocolId(),workerId,width,
    batches:Array.from({length:rounds},(_,i)=>train.flatMap(a=>a.slice(i*perDomain,(i+1)*perDomain))),
    validation:domains.flatMap(d=>draw(d,'validation',perDomain))};
}

// One edit at a time. Each incumbent is run first. The search sees only
// state counts on train, never the identity of a task in the exported policy.
export function mutations(parent,observations,width,seen=[]) {
  const candidates=[];
  for(const [state,actions] of Object.entries(space)) {
    const support=observations.filter(o=>o.states.includes(state)).length;
    if (!support) continue;
    for(const action of [...actions,'native']) {
      const rules={...parent.rules};
      if(action==='native') delete rules[state];
      else rules[state]=action;
      const policy=parsePolicy({version:1,rules});
      if(digest(policy)===digest(parent) || seen.includes(digest(policy)))continue;
      candidates.push({state,action,support,policy});
    }
  }
  // Spread the first trials over different states, then test other actions.
  candidates.sort((a,b)=>b.support-a.support);
  const used=new Set(), first=[], rest=[];
  for (const c of candidates) {
    (used.has(c.state)?rest:first).push(c);
    used.add(c.state);
  }
  return first.concat(rest).slice(0,width);
}

export function batch(plan,round,policies) {
  const validation=round==='validation';
  const tasks=validation?plan.validation:plan.batches[round];
  requireThat(tasks?.length && policies.length,'Empty batch');
  const experiment=digest([plan.manifestId,plan.source,plan.protocol,round,tasks.map(t=>t.id),policies[0]]);
  return tasks.flatMap(t=>policies.map((policy,i)=>{
    policy=parsePolicy(policy);
    const policyId=digest(policy), arm=i===0?'parent':policyId;
    return {experiment,task:t.id,benchmark:t.benchmark,group:t.group,split:t.split,round,
      source:plan.source,workerId:plan.workerId,protocol:plan.protocol,arm,policy,policyId,id:digest([experiment,t.id,arm])};
  }));
}

// Compare complete paired runs. Keep all scores (including both failures)
// in the denominator. A long unsuccessful baseline cannot buy promotion.
export function compare(tasks,base,trial,changedStates,validation=false,reverted=[]) {
  requireThat(tasks.length===base.length && tasks.length===trial.length,'Incomplete cohort');
  const pairs=tasks.map((t,i)=>{
    const a=base[i], b=trial[i];
    requireThat(a.task===t.id && b.task===t.id && a.experiment && a.experiment===b.experiment &&
      a.baseConfig && a.environment && a.modelId &&
      a.baseConfig===b.baseConfig && a.environment===b.environment &&
      a.modelId===b.modelId && [a,b].every(r=>r.ok===true && [0,1].includes(r.score) &&
        Number.isSafeInteger(r.tokens)&&r.tokens>0),'Unpaired, drifted or invalid trial '+t.id);
    // A reverted rule can have exposure on the parent side only.
    const active=changedStates.some(state=>(reverted.includes(state)?a:b).applied.includes(state));
    return {benchmark:t.benchmark,active,gain:b.score-a.score,joint:a.score*b.score===1,
      a:a.tokens,b:b.tokens};
  });
  function stats(xs) {
    const gain=sum(xs.map(p=>p.gain));
    const cost=sum(xs.map(p=>p.a)), spent=sum(xs.map(p=>p.b));
    const joint=xs.filter(p=>p.joint);
    const saving=joint.length?1-sum(joint.map(p=>p.b))/sum(joint.map(p=>p.a)):null;
    return {count:xs.length,gain,active:xs.filter(p=>p.active).length,cost,spent,
      common:joint.length,commonSaving:saving,commonWins:joint.filter(p=>p.b<p.a).length};
  }
  const all=stats(pairs), live=pairs.filter(p=>p.active), exposed=stats(live);
  const byDomain=Object.fromEntries(domains.map(d=>[d,stats(pairs.filter(p=>p.benchmark===d))]));
  const noDrop=Object.values(byDomain).every(g=>g.count>0 && g.gain>=0);
  // Prefer accuracy. On a tie require savings on completed shared successes,
  // including the exposed subset, and recompute after dropping the best outlier.
  function efficient(xs) {
    const s=stats(xs), joint=xs.filter(p=>p.joint);
    if(s.common<3 || s.spent>=s.cost || s.commonSaving<0.05 || 2*s.commonWins<=s.common) return false;
    const best=joint.reduce((a,b)=>a.a-a.b>b.a-b.b?a:b);
    return stats(joint.filter(p=>p!==best)).commonSaving>0;
  }
  const supported=exposed.count>=(validation?4:2) &&
    (!validation || Object.values(byDomain).every(g=>g.active>0));
  const eligible=noDrop && supported && (all.gain>0 ? exposed.gain>0 :
    all.gain===0 && exposed.gain>=0 && efficient(pairs) && efficient(live));
  return {eligible,all,exposed,byDomain};
}

export function bestCandidate(results) {
  return results.filter(r=>r.metrics.eligible).sort((a,b)=>b.metrics.all.gain-a.metrics.all.gain ||
    b.metrics.exposed.gain-a.metrics.exposed.gain || a.metrics.all.spent-b.metrics.all.spent)[0]?.policy ?? null;
}

export function differences(a,b) {
  return unique([...Object.keys(a.rules),...Object.keys(b.rules)]).filter(k=>a.rules[k]!==b.rules[k]);
}
export {seed};
