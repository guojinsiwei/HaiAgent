// Regression witness only. A passing check A must not imply support for a
// fresh failure on B. This file documents R5.1's current response, unmodified.
import {strict as assert} from 'node:assert';
import {RouteEvolution} from '../Delta_R51/src/route-evolution.mjs';
import {policy} from '../Delta_R51/src/route-policy.mjs';
const s={},log=[],p=new RouteEvolution(s,policy,(event,e)=>log.push({event,...e}));
const route='D1',revision=1;
p.selected({from:null,to:route,revision,source:'planner'});
for(let i=1;i<=12;i++){
  const test=i===1||i===12?'fail':i===3?'pass':null;
  const key=i===1||i===3?'A':i===12?'B':'probe-'+i;
  const r={known:true,executed:true,complete:true,id:'E'+i,test,tool:i===2?'edit':'bash',
    failure:test==='fail',changed:i===2,key,scope:i<2?'before':i===2?'edit':'after'};
  p.observe({revision,route,callId:'call-'+i},r);
  const trigger=i===12?{kind:'route_window'}:null;
  assert.equal(p.boundary({revision,route,count:i,pending:false,mayAdvance:i>=4,trigger}),false);
  if(trigger){
    const req=p.review(trigger,revision,route,false);
    assert.equal(req.exploration_preference?.action,'stay');
  }
}
const updates=log.filter(x=>x.event==='r5_policy_update');
assert.equal(updates.length,1);
assert.equal(updates[0].to,'E3');
console.log(log.filter(x=>['r5_policy_update','r5_recommendation'].includes(x.event)));
