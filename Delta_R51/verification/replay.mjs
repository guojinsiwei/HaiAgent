import {readFileSync,writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {RouteEvolution} from '../src/route-evolution.mjs';
import {policy} from '../src/route-policy.mjs';
const path=name=>new URL('../records/'+name,import.meta.url);
const traces=readFileSync(path('windows.jsonl'),'utf8').trim().split('\n').map(s=>JSON.parse(s));

// A planner-start and an actual Solver step are the only decision boundaries.
// Ignore grades, commands, model prose, and every event after the first changed request.
function replay({task,group,journal,events},withoutLearning=false) {
  const s={},log=[],pending=new Map(),jobs=new Set();
  const c=new RouteEvolution(s,withoutLearning?{...policy,learning:false}:policy,
    (event,x)=>log.push({event,...x}));
  let count=0,revision=0,route=null,progress=false,changed=null;
  for(const e of events){
    if(e.k==='act') {
      count++;
      assert.equal(e.route,route);
      pending.set(e.call,{revision,route:e.route,callId:e.call});
    }
    if(e.k==='job') {
      if(e.stage==='final')jobs.delete(e.call);
      else jobs.add(e.call);
    }
    if(e.k==='monitor' && ['progress','necessary_retry'].includes(e.verdict) &&
        e.ids.some(id=>s.turn?.rows.some(r=>r.id===id)))progress=true;
    if(e.k==='obs'){
      const binding=pending.get(e.call);
      assert(binding && e.revision===binding.revision);
      pending.delete(e.call);
      c.observe(binding,e.feature);
      if(s.turn && !s.turn.closed && revision===e.revision)
        assert.equal(s.turn.count,count-[...pending.values()].filter(x=>x.revision===revision).length);
    }
    if(e.k==='select'){
      revision=e.revision;route=e.route;count=0;progress=false;
      c.selected({...e,to:e.route});
    }
    if(e.k==='unavailable')c.failed();
    if(!route || !['step','plan'].includes(e.k))continue;
    const busy=jobs.size>0 || Array.from(pending.values()).some(x=>x.revision===revision);
    const trigger=e.k==='plan'?e.trigger:null;
    const earlier=c.boundary({revision,route,count,pending:busy,trigger,mayAdvance:count>=4,progress});
    if(!busy)progress=false;
    if(earlier || trigger) {
      const request=c.review(trigger??{kind:'route_window'},revision,route,busy || s.turn?.count!==count);
      if(earlier || request.exploration_preference){
        changed={revision,count,point:s.turn?.rows.at(-1)?.id,
          reason:earlier?s.turn.requested:'preference',action:request.exploration_preference?.action};
        break;
      }
    }
  }
  const updates=log.filter(x=>x.event==='r5_policy_update').map(x=>[x.revision,x.action,x.context,x.reward,x.reason]);
  return {task,group,journal,updates,opportunities:log.filter(x=>x.event==='r51_opportunity').length,changed};
}
function audit(events){
  const states=events.filter(x=>x.k==='baseline');
  if(!states.length)return null;
  const plans=events.filter(x=>x.k==='plan');
  const counts={selections:states.length,maxMiddle:Math.max(0,states.length-2),eligible:states.filter(x=>x.state).length,
    periods:plans.filter(x=>x.trigger.kind==='route_window').length,
    mandatory:plans.filter(x=>!['initial','route_window'].includes(x.trigger.kind)).length};
  return counts;
}
const records=traces.map(t=>({...replay(t),withoutLearning:replay(t,true).changed,baseline:audit(t.events)}));
const sums={};
for(const group of ['r5','pilot']){
  const rows=records.filter(x=>x.group===group);
  const sum=f=>rows.reduce((s,r)=>s+f(r),0);
  const totals={trials:rows.length,tasks:new Set(rows.map(r=>r.task)).size,
    updates:sum(r=>r.updates.length),updatedTrials:sum(r=>Number(r.updates.length>0)),
    opportunities:sum(r=>r.opportunities),changed:sum(r=>Number(!!r.changed)),
    changedWithoutLearning:sum(r=>Number(!!r.withoutLearning)),
    baseline:group==='r5'?Object.fromEntries(Object.keys(rows[0].baseline).map(k=>[k,sum(r=>r.baseline[k])])):null};
  sums[group]=totals;
  console.log(group,totals);
  for(const r of rows.filter(x=>x.changed || group==='r5'&&x.updates.length))
    console.log(r.task,r.changed?.reason??'-',r.changed?.point??'-',r.changed?.action??'-',r.updates.map(x=>x.at(-1)).join(','));
}
writeFileSync(path('replay.json'),JSON.stringify({sums,records},null,2)+'\n');
