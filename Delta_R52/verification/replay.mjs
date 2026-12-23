import {readFileSync,writeFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {RouteEvolution} from '../src/route-evolution.mjs';
import {policy} from '../src/route-policy.mjs';
const path=name=>new URL('../records/'+name,import.meta.url);
const traces=readFileSync(path('windows.jsonl'),'utf8').trim().split('\n').map(s=>JSON.parse(s));

// A planner-start and an actual Solver step are the only decision boundaries.
// Ignore grades, commands, model prose, and every event after the first changed request.
function replay({task,group,journal,events},mode="adaptive") {
  const s={},log=[],pending=new Map(),jobs=new Set();
  const c=new RouteEvolution(s,{...policy,fixed:mode==="fixed",learning:mode!=="off"},
    (event,x)=>log.push({event,...x}));
  let completion=false,followup=false,checks=0,baselineInterrupted=false;
  let count=0,revision=0,route=null,progress=false,changed=null;
  for(const e of events){
    if(e.k==='intervention' && group==='r51'){
      // From here the observed prefix includes an R5.1-specific intervention.
      baselineInterrupted=true;
      break;
    }
    if(e.k==='completion'){completion=true;followup=false;}
    if(e.k==='advisory'){followup=true;checks=e.checks??0;}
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
    if(!trigger && !earlier){
      const probe=c.probe({review:completion,followup,checks,pending:busy});
      if(probe){
        changed={revision,count,point:probe.anchor,reason:probe.kind,action:probe.action};
        break;
      }
    }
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
  return {task,group,journal,updates,baselineInterrupted,spanChanges:log.filter(e=>e.event==='r52_span_observation'&&e.changed).length,opportunities:log.filter(x=>x.event==='r51_opportunity').length,changed};
}
// Only compare first divergent requests. Matching suggestions end the common
// historical prefix too, even when the following tool might have been identical.
const records=traces.map(t=>{
  const a=replay(t),f=replay(t,'fixed'),off=replay(t,'off');
  return {...a,fixed:f.changed,off:off.changed,differs:JSON.stringify(f.changed)!==JSON.stringify(a.changed)};
});
const sums={};
for(const group of ['r5','r51','pilot']){
  const rows=records.filter(x=>x.group===group);
  const n=fn=>rows.filter(fn).length;
  const actions={};
  for(const {changed} of rows)if(changed)actions[changed.action]=(actions[changed.action]??0)+1;
  sums[group]={trials:rows.length,adaptive:n(x=>x.changed),fixed:n(x=>x.fixed),
    off:n(x=>x.off),differs:n(x=>x.differs),adaptedSpan:n(x=>x.spanChanges>0),
    censored:n(x=>x.baselineInterrupted),actions};
  console.log(group,sums[group]);
  for(const x of rows.filter(x=>x.differs))console.log(x.task,x.changed?.point,x.changed?.action,x.fixed?.point,x.fixed?.action);
}
assert.equal(new Set(traces.map(x=>x.journal)).size,traces.length);
assert.equal(records.filter(x=>x.group==='r5').length,12);
writeFileSync(path('replay.json'),JSON.stringify({sums,records},null,2)+'\n');
