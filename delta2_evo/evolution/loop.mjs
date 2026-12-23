import {digest} from '../src/policy.mjs';
import {batch,seed,mutations,compare,bestCandidate,differences} from './study.mjs';

// Rebuild each generation from its immutable run receipts. Never fit on a
// partly finished cohort, and compare the final policy to generation zero.
export function advance(plan,lookup,{firstRoundOnly=false}={}) {
  let parent=seed;
  const history=[], seen=[], summary=[], leases=new Set();
  function gather(jobs) {
    const pending=[], rows=new Map();
    for(const job of jobs) {
      const data=lookup(job);
      if(!data) {pending.push(job); continue;}
      if(!data.ok || data.task!==job.task || data.arm!==job.arm || data.experiment!==job.experiment ||
          !data.leases?.length || data.requests!==data.leases.length)
        throw Error('Invalid trial '+job.id);
      for(const id of data.leases) {
        if(leases.has(id))throw Error('Reused physical request');
        leases.add(id);
      }
      if(!rows.has(job.arm))rows.set(job.arm,[]);
      rows.get(job.arm).push(data);
      summary.push({id:job.id,...data});
    }
    return {pending,rows};
  }
  const wait=jobs=>({status:'pending',jobs,history,summary});
  for(const [round,tasks] of plan.batches.entries()) {
    const prior=gather(batch(plan,round,[parent]));
    if(prior.pending.length)return wait(prior.pending);
    const base=prior.rows.get('parent');
    const proposals=mutations(parent,base,plan.width,seen);
    const trials=gather(batch(plan,round,[parent,...proposals.map(c=>c.policy)]).filter(j=>j.arm!=='parent'));
    if(trials.pending.length)return wait(trials.pending);
    const evaluated=proposals.map(c=>({...c,metrics:compare(tasks,base,trials.rows.get(digest(c.policy)),
      [c.state],false,c.action==='native'?[c.state]:[])}));
    const winner=bestCandidate(evaluated);
    history.push({round,parent,evaluated,winner});
    seen.push(...proposals.map(c=>digest(c.policy)));
    if(winner)parent=winner;
    if(firstRoundOnly)return {status:'round_complete',incumbent:parent,history,summary};
  }
  const changes=differences(seed,parent);
  if(!changes.length)return {status:'unchanged',policy:seed,history,summary};
  const validation=gather(batch(plan,'validation',[seed,parent]));
  if(validation.pending.length)return wait(validation.pending);
  const metrics=compare(plan.validation,validation.rows.get('parent'),
    validation.rows.get(digest(parent)),changes,true);
  return {status:metrics.eligible?'promoted':'rejected',policy:metrics.eligible?parent:seed,
    history,validation:metrics,summary};
}
