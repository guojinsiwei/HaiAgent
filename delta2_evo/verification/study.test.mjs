import test from 'node:test';
import assert from 'node:assert/strict';
import {schedule,compare,mutations,seed} from '../evolution/study.mjs';
import {advance} from '../evolution/loop.mjs';
import pilot from '../datasets/pilot.json' with {type:'json'};

const plan=schedule(pilot);
function mock(job,{regress=false,noExecution=false}={}) {
  const isNew=job.arm!=='parent', fresh=job.round==='validation';
  return {ok:true,task:job.task,arm:job.arm,experiment:job.experiment,baseConfig:'v2',modelId:'same',
    environment:job.task,leases:[job.id],requests:1,states:['initial','alternatives','blocked','repeated'],
    score:regress && fresh && isNew && job.benchmark==='swegym'?0:1,
    tokens:1000-100*Object.keys(job.policy.rules).length,
    applied:noExecution?[]:Object.keys(job.policy.rules)};
}
test('pilot uses 24 train and 12 held-out tasks with no overlap',()=>{
  assert.deepEqual(schedule(structuredClone(pilot)),plan);
  assert.equal(new Set(plan.batches.flat().map(t=>t.id)).size,24);
  assert.equal(plan.validation.length,12);
  const train=new Set(plan.batches.flat().map(t=>t.group));
  assert.ok(plan.validation.every(t=>!train.has(t.group)));
  for(const patch of [{group:pilot.tasks[0].group},{sourceSplit:'test'}]){
    const m=structuredClone(pilot);
    Object.assign(m.tasks.find(t=>t.split==='validation'),patch);
    assert.throws(()=>schedule(m));
  }
});
test('selection only uses supported states, with one mutation per candidate',()=>{
  const choices=mutations(seed,[{states:['blocked']}],8);
  assert.deepEqual(choices.map(c=>c.action),['branch','propose','compare']);
  for (const c of choices) assert.deepEqual(Object.keys(c.policy.rules),['blocked']);
});
test('two generations, then one held-out validation against generation zero',()=>{
  const rows=new Map(), rounds=[];
  let output=advance(plan,j=>rows.get(j.id));
  while(output.status==='pending'){
    assert.ok(rounds.length<5);
    const jobs=output.jobs;
    rounds.push([jobs[0].round,jobs.length]);
    if(jobs[0].round==='validation'){
      assert.ok(jobs.filter(j=>j.arm==='parent').every(j=>Object.keys(j.policy.rules).length===0));
      assert.ok(jobs.filter(j=>j.arm!=='parent').every(j=>Object.keys(j.policy.rules).length===2));
    }
    for(const j of jobs)rows.set(j.id,mock(j));
    output=advance(plan,j=>rows.get(j.id));
  }
  assert.deepEqual(rounds,[[0,12],[0,24],[1,12],[1,24],['validation',24]]);
  assert.equal(output.status,'promoted');
  assert.equal(Object.keys(output.policy.rules).length,2);
  assert.equal(advance(plan,j=>mock(j,{regress:true})).status,'rejected');
  assert.equal(advance(plan,j=>mock(j,{noExecution:true})).status,'unchanged');
});
test('one large outlier, absent rollout or mixed models cannot win',()=>{
  const tasks=plan.validation;
  const base=tasks.map(t=>({task:t.id,experiment:'study',environment:'env',baseConfig:'cfg',
    modelId:'m',applied:[],ok:true,tokens:100,score:1}));
  base[0].tokens=900000;
  const trial=base.map(x=>({...x,tokens:100,applied:['initial']}));
  const evaluate=()=>compare(tasks,base,trial,['initial'],true);
  assert.equal(evaluate().eligible,false);
  trial[0].modelId='other';
  assert.throws(evaluate,/invalid trial/);
  trial.shift();
  assert.throws(evaluate,/Incomplete/);
  assert.throws(()=>advance(plan,j=>({...mock(j),leases:['duplicate']})),/Reused/);
});
test('accuracy takes precedence over token volume; a domain regression vetoes promotion',()=>{
  const tasks=plan.validation;
  const base=tasks.map(t=>({task:t.id,experiment:'study',environment:'env',baseConfig:'cfg',
    modelId:'m',applied:[],ok:true,tokens:100,score:t.benchmark==='appworld'?0:1}));
  const trial=base.map(x=>({...x,tokens:200,score:1,applied:['blocked']}));
  assert.equal(compare(tasks,base,trial,['blocked'],true).eligible,true);
  assert.equal(compare(tasks,base,trial,['initial'],true).eligible,false);
  for(const row of base)row.applied=['initial'];
  assert.equal(compare(tasks,base,trial,['initial'],true).eligible,false);
  assert.equal(compare(tasks,base,trial,['initial'],true,['initial']).eligible,true);
  trial.at(-1).score=0;
  assert.equal(compare(tasks,base,trial,['blocked'],true).eligible,false);
});
