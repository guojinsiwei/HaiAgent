import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Controller } from '../src/core.mjs';

async function fixture(t) {
  const directory=await mkdtemp(join(tmpdir(),'thld-v2-'));
  t.after(()=>rm(directory,{recursive:true,force:true}));
  const calls=[];
  const c=new Controller({task:'Implement and verify the public requirements.',directory,complete:async req=>{
    calls.push(req.role);
    if(req.role==='monitor')return JSON.stringify({replan:false,reason:'Collect a different discriminating observation before revising the mechanism.'});
    if(req.role==='critic')return JSON.stringify({complete:false,evidence:[],reason:'Run the missing requirement check.'});
    return JSON.stringify({route:'Measure and implement the bottleneck.',checks:['Public checks pass.'],candidates:[
      {route:'Measure and implement the bottleneck.',progress:'Public runtime improves.',abandon:'No improvement after bounded measurements.',score:0.8,reason:'Observed task supports this.'},
      {route:'Replace the algorithm.',progress:'Same answers with fewer operations.',abandon:'Accuracy regresses.',score:0.5,reason:'More uncertainty.'}
    ]});
  }});
  const observe=(command,text='ok',exitCode=0)=>c.observe({id:String(c.observationCount),tool:'bash',args:JSON.stringify({command,description:`label ${c.observationCount}`}),text,exitCode});
  return {c,calls,observe};
}

test('v2 gathers observations, compares candidates and reviews numeric-jitter loops',async t=>{
  const {c,calls,observe}=await fixture(t);
  await c.beforeStep(); assert.deepEqual(calls,[]);
  await observe('ls');await c.beforeStep();assert.deepEqual(calls,[]);
  await observe('cat public-check');await c.beforeStep();assert.deepEqual(calls,['planner']);
  assert.equal(c.candidates.length,2);
  for(let i=0;i<3;i++){await observe('time kernel',`ms ${Math.random()}`);await c.beforeStep();}
  assert.equal(calls.at(-1),'monitor');assert.equal(c.recoveries,1);
  // Neither successful reads between repeats nor descriptive labels hide the loop.
  for(let i=0;i<3;i++){await observe('time kernel',`ms ${i}`);await observe(`read ${i}`);await c.beforeStep();}
  assert.equal(c.recoveries,2);
});

test('more than three recovery episodes retain execution; auxiliary cap is not a task abort',async t=>{
  const {c,observe}=await fixture(t);
  await observe('ls');await observe('cat checks');await c.beforeStep();
  for(let i=0;i<50;i++){await observe('time kernel',`ms ${i}`);await c.beforeStep();}
  assert.ok(c.recoveries>3);assert.equal(c.status.roleCalls,12);
  assert.equal(c.status.state,'running');assert.match(c.feedback,/allowance exhausted/);
});

test('completion may receive more than two reviews when new evidence exists',async t=>{
  const {c,observe}=await fixture(t);
  for(let i=0;i<4;i++){await observe(`verify ${i}`,`check ${i}`);assert.match(await c.beforeFinish(),/more work/);}
  assert.equal(c.finishAttempts,4);
  await assert.rejects(c.beforeFinish(),/no new execution evidence/);
});

test('unchanged panel does not churn evidence IDs into the cache prefix',async t=>{
  const {c,observe}=await fixture(t);
  await observe('ls');await observe('cat checks');await c.beforeStep();
  const panel=c.panel();await observe('new check','new result');
  assert.equal(c.panel(),panel);
});

test('historical timing-loop trajectories trigger review within three repetitions',async t=>{
  const traces=JSON.parse(await readFile(new URL('./fixtures/timing-loop-commands.json',import.meta.url),'utf8').then(s=>s.replace(/^\uFEFF/,'')));
  for(const task of ['portfolio-optimization','largest-eigenval','tune-mjcf']){
    const {c,observe}=await fixture(t);
    await observe('ls');await observe('cat checks');await c.beforeStep();
    const repeated=traces[task];
    for(let i=0;i<3;i++){await observe(repeated,`measurement ${i}`);await c.beforeStep();}
    assert.equal(c.recoveries,1,task);
  }
});

test('execution guard blocks jitter loops but permits a changed probe',async t=>{
  const {c,observe}=await fixture(t);
  for(let i=0;i<6;i++)await observe('time kernel',`ms ${i}`);
  assert.match(c.admit('bash',{command:'time kernel',description:'renamed',timeoutMs:999}),/six times/);
  assert.equal(c.admit('bash',{command:'cat implementation'}),null);
});

test('v2 rejects an inferior selection and fabricated change evidence',async t=>{
  const {c,observe}=await fixture(t);
  await observe('ls');await observe('cat checks');await c.beforeStep();
  const first=c.route.route;
  c.complete=async ({role})=>JSON.stringify(role==='monitor'?{replan:true,reason:'No task progress.'}:{
    route:'Replace the algorithm.',checks:['Public checks pass.'],
    candidates:[{route:'Replace the algorithm.',progress:'Faster.',abandon:'Wrong answer.',score:0.1,reason:'Weak.'},
      {route:'Use a proven library.',progress:'Public tests pass.',abandon:'Unavailable.',score:0.9,reason:'Strong.'}],
    change:{dimension:'mechanism',before:first,after:'Library',reason:'Observed stagnation.',evidence:['invented']}
  });
  await c.flow('stalled');assert.equal(c.route.route,first);assert.equal(c.status.protocolErrors,1);
});

test('v2 selects a new evidenced route and retains two bounded candidates',async t=>{
  const {c,observe}=await fixture(t);
  await observe('ls');await observe('cat checks');await c.beforeStep();
  const evidence=JSON.parse(await observe('test','Wrong output',1)).id;
  c.complete=async ({role})=>JSON.stringify(role==='monitor'?{replan:true,reason:'Current algorithm fails.'}:{
    route:'Use a proven library.',checks:['Public tests pass.'],
    candidates:[{route:'Replace the algorithm.',progress:'Faster.',abandon:'Wrong answer.',score:0.1,reason:'Weak.'},
      {route:'Use a proven library.',progress:'Public tests pass.',abandon:'Unavailable.',score:0.9,reason:'Strong.'}],
    change:{dimension:'mechanism',before:'Implement custom kernel',after:'Use library',reason:'Public check failed.',evidence:[evidence]}
  });
  await c.flow('stalled');assert.equal(c.route.route,'Use a proven library.');
  assert.equal(c.candidates.length,2);assert.equal(c.failedRoutes.length,1);assert.equal(c.status.protocolErrors,0);
});
