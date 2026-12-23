// Run with node Delta_R52_policy_audit/audit.mjs. No raw commands, grades or external calls.
import {readFileSync,writeFileSync} from 'node:fs';
import {strict as assert} from 'node:assert';
import {RouteEvolution} from '../Delta_R51/src/route-evolution.mjs';
import {policy} from '../Delta_R51/src/route-policy.mjs';
import {isRead,usable} from '../Delta_R51/src/route-observation.mjs';

const read=f=>readFileSync(new URL(f,import.meta.url),'utf8');
const windows=read('../Delta_R51/records/windows.jsonl').trim().split('\n').map(x=>JSON.parse(x));
const expected=JSON.parse(read('../Delta_R51/records/replay.json')).records;
const isStable=r=>usable(r)&&isRead(r)&&!!r.key&&r.known&&!r.changed&&!r.failure&&
  r.checkStatus!=='public_check_passed'&&!r.test&&(r.exitCode==null || r.exitCode===0);
const distinct=rows=>new Set(rows.map(x=>x.result)).size;
const edited=r=>['edit','write'].includes(r.tool)&&r.changed&&usable(r);
function credit(rows,until=rows.length-1) {
  const q=rows[until],prior=rows.slice(0,until);
  if(!q||q.test!=='pass'||!q.key)return null;
  const i=prior.findLastIndex(x=>x.test==='fail'&&x.key===q.key);
  return {id:q.id,priorFail:i>=0,editAfterFail:i>=0&&prior.slice(i+1).some(edited)};
}

// A fixed comparator uses the same progress, pending, route and window protections.
// It has no score updates, just a trigger after two blocks of stable reads.
// A second sensitivity check keeps the R5.1 policy, ignoring only the cost of
// additional reads when every checked output is new within the current revision.
class Probe extends RouteEvolution {
  settle(t,reward,reason) {
    if(this.mode==='novelty'&&reason==='inspection_cost'){
      const start=t.rows.length-(t.count-t.trial.start);
      const additional=t.rows.slice(start);
      const prior=t.rows.slice(0,start).filter(r=>isStable(r)&&r.scope===additional[0]?.scope);
      if(distinct([...prior,...additional])-distinct(prior)===additional.length)reward=0;
    }
    return super.settle(t,reward,reason);
  }
}
function audit(example,mode){
  const {events}=example,state={},log=[],pending=new Map(),jobs=new Set(),seen=[];
  const disabled=mode==='fixed'||mode==='off';
  const p=new Probe(state,disabled?{...policy,learning:false}:policy,(event,e)=>log.push({event,...e}));
  p.mode=mode;
  let revision=0,count=0,route=null,progress=false,point=null,trail=null;
  for(const e of events){
    if(e.k==='act'){
      assert.equal(e.route,route);
      count++;
      pending.set(e.call,{revision,route,callId:e.call});
    }
    if(e.k==='job'){
      if(e.stage==='final')jobs.delete(e.call);
      else jobs.add(e.call);
    }
    if(e.k==='monitor'&&['progress','necessary_retry'].includes(e.verdict)&&
       e.ids.some(id=>state.turn?.rows.some(x=>x.id===id)))progress=true;
    if(e.k==='obs'){
      const b=pending.get(e.call);assert.equal(b.revision,e.revision);
      pending.delete(e.call);
      p.observe(b,e.feature);
      seen.push({...e.feature,revision:e.revision});
    }
    if(e.k==='select'){
      revision=e.revision;route=e.route;count=0;progress=false;
      p.selected({...e,to:route});
    }
    if(e.k==='unavailable')p.failed();
    if(!route||!['step','plan'].includes(e.k))continue;
    const busy=jobs.size>0||Array.from(pending.values()).some(x=>x.revision===revision);
    const trigger=e.k==='plan'?e.trigger:null;
    const before=log.length;
    const early=p.boundary({revision,route,count,pending:busy,trigger,mayAdvance:count>=4,progress});
    if(!busy)progress=false;
    const t=state.turn;
    const opportunity=log.slice(before).find(x=>x.event==='r51_opportunity');
    const last=t?.rows.slice(-8)??[];
    const fixed=mode==='fixed'&&opportunity?.decision==='continue'&&!trigger&&!busy&&
      !state.advanced&&count>=8&&count<12&&last.length===8&&
      (t.protectedAt==null||count-t.protectedAt>=4)&&
      last.every(x=>isStable(x)&&x.scope===last[0].scope);
    if(early||trigger||fixed){
      const req=p.review(trigger??{kind:'route_window'},revision,route,busy||t?.count!==count);
      if(early||req.exploration_preference||fixed){
        point={revision,count,point:t?.rows.at(-1)?.id,reason:early?t.requested:fixed?'fixed_8':'preference',
          action:fixed?'switch':req.exploration_preference?.action};
        trail={distinctOutputs:distinct(last),distinctKeys:new Set(last.map(x=>x.key)).size,
          newOutputsInLast4:distinct(last)-distinct(last.slice(0,-4))};
        break;
      }
    }
  }
  const updates=log.filter(x=>x.event==='r5_policy_update');
  const tests=updates.filter(x=>x.reason==='observed_test_pass').map(x=>{
    const end=seen.findIndex(r=>r.id===x.to);
    const part=seen.slice(0,end+1);
    const i=part.findLastIndex(r=>r.test==='pass');
    const f=credit(part,i);assert(f);
    const same=part.filter(r=>r.revision===x.revision);
    const now=credit(same,same.findLastIndex(r=>r.test==='pass'));
    return {...f,sameRevisionFail:!!now?.priorFail,sameRevisionRecovery:!!now?.editAfterFail};
  });
  return {point,trail,tests,updates:updates.length};
}
const rows=windows.map(example=>{
  const {group,task,journal}=example;
  const orig=expected.find(x=>x.journal===journal);
  const native=audit(example,'r51'),off=audit(example,'off'),fixed=audit(example,'fixed'),novelty=audit(example,'novelty');
  assert.deepEqual(native.point,orig.changed);
  assert.equal(native.updates,orig.updates.length);
  assert.deepEqual(off.point,orig.withoutLearning);
  return {group,task,journal,native,off:off.point,fixed:fixed.point,novelty:novelty.point};
});
const same=(a,b)=>a?.point===b?.point&&a?.revision===b?.revision&&a?.action===b?.action;
const summarize=group=>{
  const list=rows.filter(x=>x.group===group),points=list.filter(x=>x.native.point),tests=list.flatMap(x=>x.native.tests);
  return {count:list.length,updates:list.reduce((n,r)=>n+r.native.updates,0),
    changes:points.length,fixedChanges:list.filter(x=>x.fixed).length,
    fixedMismatch:list.filter(x=>!same(x.native.point,x.fixed)).length,
    noveltyChanges:list.filter(x=>x.novelty).length,
    last4Novel:points.filter(x=>x.native.trail.newOutputsInLast4===4).length,
    testCredits:tests.length,priorFail:tests.filter(x=>x.priorFail).length,
    sameRevisionFail:tests.filter(x=>x.sameRevisionFail).length,
    sameRevisionRecovery:tests.filter(x=>x.sameRevisionRecovery).length};
};
const summary={r5:summarize('r5'),pilot:summarize('pilot')};
console.log(summary);
for(const r of rows.filter(x=>!same(x.native.point,x.fixed)||x.novelty))console.log(r.task,r.native.point,r.fixed,r.novelty);
writeFileSync(new URL('audit.json',import.meta.url),JSON.stringify({summary,rows},null,2)+'\n');
