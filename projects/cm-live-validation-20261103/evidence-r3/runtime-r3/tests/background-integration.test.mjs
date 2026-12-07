// Real child processes and native registry state transitions, with FABRICATED
// model/gate artifacts confined to disposable temporary stores. No network/GUI.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {experienceId} from '../yz_source/src/collaboration-experience.mjs';
import {sourceLock} from '../lib/source-lock.mjs';
import {BackgroundWorker,executeEvaluationArm} from '../lib/background.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const FIXTURE=path.join(ROOT,'tests','fixtures','background-evaluator.mjs');
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
function write(file,value){fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(value));return file;}
function createCandidate(dir,store,task='synthetic-training') {
  const current=store.read(),active=current.versions[current.active];
  const source={taskId:task,halted:'unit test complete',events:[
    {type:'role_applied',role:'planner',step:0},
    {type:'role_applied',role:'monitor',step:1},
    {type:'halt',reason:'unit test complete',step:1}],
    evidence:{E1:{executed:true,complete:true,receipt_status:'success'}},
    feedback:[{role:'monitor',step:1,latest_action:{evidence_id:'E1',outcome:'ineffective'}}],
    collaborationEvolution:{schema_version:1,mode:'enforce',version_id:active.policy_id,experiences:active.experiences}};
  // Declared production fields are intentionally fabricated to exercise the
  // trusted-runner boundary. The temporary store is never used by real tasks.
  const sourceMeta=store.ingest(JSON.stringify(source),'production_snapshot');
  const content={condition:'A dialog prerequisite is not established',avoid_when:'The current observation already verifies the prerequisite',
    lesson:'Make the prerequisite explicit before repeating the operation',
    roles:{planner:'Describe the prerequisite check',solver:'Observe the prerequisite',monitor:'Report what the check showed'},signals:['dialog']};
  const experience={...content,id:experienceId(content),sources:[{task_id:task,snapshot_sha256:sourceMeta.snapshot_sha256,
    evidence_ids:['E1'],event_indices:[1],outcome:'ineffective'}]};
  const response={experiences:[experience],retire_ids:[],reason:'Synthetic training fixture'};
  const request={unit_fixture:true,messages:[{role:'user',content:JSON.stringify({source_sha256:sourceMeta.snapshot_sha256,
    task:{taskId:task},events:source.events.map((value,index)=>({index,value})),
    evidence:Object.entries(source.evidence).map(([id,value])=>({id,value})),existing_experiences:active.experiences})}]};
  const requestPath=write(path.join(dir,'analysis-request.json'),request),responsePath=write(path.join(dir,'analysis-response.json'),response);
  return store.propose({source_sha256:sourceMeta.snapshot_sha256,...response,analysis:{provenance:'real_model',
    request_path:requestPath,response_path:responsePath,request_sha256:hash(fs.readFileSync(requestPath)),response_sha256:hash(fs.readFileSync(responsePath))}});
}
function fixtureSuite(dir,behavior) {
  const invocationLog=path.join(dir,'child-invocations.jsonl');
  const base={unit_fixture:true,invocation_log:invocationLog};
  const cases=['normal','failure','task'].map(kind=>({case_id:kind,task_id:'heldout-'+kind,...base,
    ...(kind==='task'?{}:{kind}),...(behavior&&kind==='normal'?{test_behavior:behavior}:{}),
    fixture_dir:path.join(dir,'fixtures',kind)}));
  for(const c of cases){write(path.join(c.fixture_dir,'controller.json'),{unit_fixture:true});write(path.join(c.fixture_dir,'config.json'),{unit_fixture:true});}
  return {suite:write(path.join(dir,'suite.json'),{schema_version:1,local_cases:cases.slice(0,2),task_cases:cases.slice(2)}),invocationLog};
}
function childRunner(requestFile) {
  return new Promise((resolve,reject)=>{
    const child=spawn(process.execPath,[FIXTURE,requestFile],{shell:false,windowsHide:true,stdio:['ignore','pipe','pipe']});
    let stdout='',stderr='';child.stdout.on('data',b=>stdout+=b);child.stderr.on('data',b=>stderr+=b);
    child.once('error',reject);child.once('close',(code,signal)=>resolve({exit_code:code,signal,stdout,stderr}));
  });
}
function invocationCount(file){return fs.existsSync(file)?fs.readFileSync(file,'utf8').trim().split('\n').filter(Boolean).length:0;}

function setup(t,behavior,overrides={}) {
  fs.mkdirSync(path.join(ROOT,'.test-tmp'),{recursive:true});
  const dir=fs.mkdtempSync(path.join(ROOT,'.test-tmp','background-integration-'));
  // Keep artifacts for debugging under an explicit synthetic marker. The parent
  // test workspace is excluded from source locking and never a production store.
  write(path.join(dir,'SYNTHETIC-TEST.json'),{unit_fixture:true,no_network:true,no_gui:true});
  const registry=path.join(dir,'registry'),store=new ExperienceStore(registry);
  store.init(sourceLock(ROOT).sha256);
  const initial=store.read().active,candidate=createCandidate(dir,store),suite=fixtureSuite(dir,behavior);
  const config={schema_version:1,registry,workspace:path.join(dir,'worker'),python:'synthetic callback only',node:process.execPath,
    suite:suite.suite,budget_cny:2,per_case_budget_cny:0.2,max_jobs:4,poll_seconds:1,case_timeout_seconds:30,cost_ratio_limit:1,
    allow_live:true,...overrides};
  return {dir,store,initial,candidate,config,...suite};
}

test('actual subprocesses produce report, native store auto-promotes, and next task resolves the new active version',async t=>{
  const f=setup(t),worker=new BackgroundWorker(f.config,{executeArm:childRunner});
  await worker.runOnce();
  assert.equal(f.store.read().active,f.candidate.id);
  assert.equal(invocationCount(f.invocationLog),6);
  const state=worker.status();
  assert.ok(Object.values(state.jobs).some(j=>j.status==='promoted'));
  const resolved=await new Promise((resolve,reject)=>{
    const child=spawn(process.execPath,[path.join(ROOT,'cli.mjs'),'runtime-config','--registry',f.config.registry,'--mode','enforce'],
      {shell:false,windowsHide:true,stdio:['ignore','pipe','pipe']});
    let stdout='',stderr='';child.stdout.on('data',b=>stdout+=b);child.stderr.on('data',b=>stderr+=b);
    child.once('error',reject);child.once('close',code=>code===0?resolve(JSON.parse(stdout)):reject(Error(stderr)));
  });
  assert.equal(resolved.registry_version_id,f.candidate.id);
  assert.equal(resolved.config.experiences[0].lesson,f.candidate.experiences[0].lesson);
  // Simulate interruption after store.promote committed but before the worker's
  // final status write. Recovery must recognize the existing activation report.
  const interrupted=worker.status();Object.values(interrupted.jobs)[0].status='evaluating';
  fs.writeFileSync(worker.filename,JSON.stringify(interrupted));
  // A completed job survives a new worker instance without duplicate invocation.
  const recovered=await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.ok(Object.values(recovered.jobs).some(j=>j.status==='promoted'));
  assert.equal(invocationCount(f.invocationLog),6);
});

test('a real subprocess candidate regression is rejected without changing active',async t=>{
  const f=setup(t,'regression'),worker=new BackgroundWorker(f.config,{executeArm:childRunner});
  await worker.runOnce();
  assert.equal(f.store.read().active,f.initial);
  assert.ok(Object.values(worker.status().jobs).some(j=>j.status==='rejected'));
  const calls=invocationCount(f.invocationLog);assert.ok(calls>0);
  await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.equal(invocationCount(f.invocationLog),calls);
});

test('missing output and unknown accounting never auto-publish or rerun the paid boundary',async t=>{
  for(const behavior of ['missing_bundle','unsettled']) {
    const f=setup(t,behavior),worker=new BackgroundWorker(f.config,{executeArm:childRunner});
    await worker.runOnce();
    assert.equal(f.store.read().active,f.initial);
    assert.ok(Object.values(worker.status().jobs).some(j=>['failed','indeterminate'].includes(j.status)));
    const calls=invocationCount(f.invocationLog);assert.equal(calls,1);
    await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
    assert.equal(invocationCount(f.invocationLog),calls);
  }
});

test('persistent total budget stops further subprocess calls and keeps the old version',async t=>{
  const f=setup(t,undefined,{budget_cny:0.05,per_case_budget_cny:0.02}),worker=new BackgroundWorker(f.config,{executeArm:childRunner});
  await worker.runOnce();
  assert.equal(f.store.read().active,f.initial);
  assert.ok(Object.values(worker.status().jobs).some(j=>j.status==='blocked_budget'));
  const calls=invocationCount(f.invocationLog);assert.ok(calls<=4);
  await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.equal(invocationCount(f.invocationLog),calls);
});

test('actual Python evaluator accepts worker transport files and records zero-spend authorization refusal',async t=>{
  const f=setup(t),output=path.join(f.dir,'actual-python-arm');fs.mkdirSync(output);
  const request={schema_version:1,case:{case_id:'normal',task_id:'heldout-normal',kind:'normal',role:'monitor',
      fixture_dir:path.join(f.dir,'fixtures','normal'),expect:{checks:[{path:'answer.verdict',equals:'uncertain'}]}},
    task_level:false,arm:'baseline',version:f.store.read().versions[f.initial],runtime_sha256:sourceLock(ROOT).sha256,
    output_dir:output,budget_cny:0.2,allow_live:false,node:process.execPath,base_dir:f.dir};
  const requestFile=write(path.join(output,'runner-request.json'),request);
  const run=await executeEvaluationArm(requestFile,{python:'python',case_timeout_seconds:30});
  assert.equal(run.exit_code,1);
  const failure=JSON.parse(fs.readFileSync(path.join(output,'failure.json'),'utf8'));
  assert.match(failure.reason,/allow_live=true/);
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(output,'accounting.json'),'utf8')),{settled:true,cost:0,calls:0});
  assert.equal(fs.existsSync(path.join(output,'model-responses.jsonl')),false);
});

test('completed arm tampering is detected before automatic publication',async t=>{
  const f=setup(t);
  const worker=new BackgroundWorker(f.config,{executeArm:async requestFile=>{
    const result=await childRunner(requestFile);
    if(invocationCount(f.invocationLog)===6) {
      const request=JSON.parse(fs.readFileSync(requestFile,'utf8'));
      fs.writeFileSync(path.join(path.dirname(request.output_dir),'0-baseline','response.json'),'tampered completed arm');
    }
    return result;
  }});
  await worker.runOnce();
  assert.equal(f.store.read().active,f.initial);
  const job=Object.values(worker.status().jobs)[0];assert.equal(job.status,'rejected');
  assert.match(job.reason,/hash mismatch/);
});

test('fixture drift between subprocess arms stops evaluation before another invocation',async t=>{
  const f=setup(t);
  const worker=new BackgroundWorker(f.config,{executeArm:async requestFile=>{
    const result=await childRunner(requestFile);
    fs.writeFileSync(path.join(f.dir,'fixtures','normal','controller.json'),'changed after first arm');
    return result;
  }});
  await worker.runOnce();
  assert.equal(invocationCount(f.invocationLog),1);
  assert.equal(f.store.read().active,f.initial);
  const job=Object.values(worker.status().jobs)[0];assert.equal(job.status,'failed');
  assert.match(job.reason,/input changed/);
});

test('completed child artifacts recover a lost settlement write without repeating that arm',async t=>{
  const f=setup(t),stop=path.join(f.config.workspace,'stop-request.json');
  const worker=new BackgroundWorker(f.config,{executeArm:async requestFile=>{
    const result=await childRunner(requestFile);write(stop,{unit_fixture:true});return result;
  }});
  await worker.runOnce();
  assert.equal(invocationCount(f.invocationLog),1);
  const interrupted=worker.status(),job=Object.values(interrupted.jobs)[0],attempt=job.attempts[0];
  assert.equal(attempt.status,'settled');
  interrupted.spent_cny-=attempt.cost_cny;interrupted.reserved_cny+=attempt.reserved_cny;
  delete attempt.cost_cny;delete attempt.calls;delete attempt.bundle;delete attempt.execution;
  attempt.status='running';job.status='running';
  fs.writeFileSync(worker.filename,JSON.stringify(interrupted));fs.unlinkSync(stop);
  const resumed=await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.equal(f.store.read().active,f.candidate.id);
  assert.equal(invocationCount(f.invocationLog),6);
  assert.ok(Math.abs(resumed.spent_cny-0.06)<1e-9);assert.equal(resumed.reserved_cny,0);
  assert.equal(Object.values(resumed.jobs)[0].attempts[0].recovered_complete,true);
});

test('stop after final subprocess defers publication and restart publishes without any new calls',async t=>{
  const f=setup(t),stop=path.join(f.config.workspace,'stop-request.json');
  const worker=new BackgroundWorker(f.config,{executeArm:async requestFile=>{
    const result=await childRunner(requestFile);
    if(invocationCount(f.invocationLog)===6)write(stop,{unit_fixture:true});return result;
  }});
  await worker.runOnce();assert.equal(invocationCount(f.invocationLog),6);
  assert.equal(f.store.read().active,f.initial);
  fs.unlinkSync(stop);
  await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.equal(f.store.read().active,f.candidate.id);assert.equal(invocationCount(f.invocationLog),6);
});

test('recovered or previously settled bad local pair blocks task interaction without new calls',async t=>{
  for(const lostSettlement of [false,true]) {
    const f=setup(t,'regression'),worker=new BackgroundWorker(f.config,{executeArm:childRunner});
    await worker.runOnce();assert.equal(invocationCount(f.invocationLog),2);
    const interrupted=worker.status(),job=Object.values(interrupted.jobs)[0];
    job.status=lostSettlement?'running':'queued';
    if(lostSettlement) {
      const attempt=job.attempts.at(-1);
      interrupted.spent_cny-=attempt.cost_cny;interrupted.reserved_cny+=attempt.reserved_cny;
      delete attempt.cost_cny;delete attempt.calls;delete attempt.bundle;delete attempt.execution;attempt.status='running';
    }
    fs.writeFileSync(worker.filename,JSON.stringify(interrupted));
    const resumed=await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
    assert.equal(Object.values(resumed.jobs)[0].status,'rejected');
    assert.equal(invocationCount(f.invocationLog),2,'known local regression must not reach task-level evaluation');
    assert.equal(f.store.read().active,f.initial);
    if(lostSettlement)assert.equal(Object.values(resumed.jobs)[0].attempts.at(-1).recovered_complete,true);
  }
});

test('successful child with conflicting cost records keeps reservation and blocks all future launches',async t=>{
  const f=setup(t),worker=new BackgroundWorker(f.config,{executeArm:async requestFile=>{
    const result=await childRunner(requestFile),request=JSON.parse(fs.readFileSync(requestFile));
    write(path.join(request.output_dir,'accounting.json'),{settled:true,cost:0,calls:1});return result;
  }});
  const state=await worker.runOnce();assert.equal(invocationCount(f.invocationLog),1);
  assert.equal(state.spent_cny,0);assert.equal(state.reserved_cny,f.config.per_case_budget_cny);
  assert.equal(state.requires_reconciliation,true);assert.equal(Object.values(state.jobs)[0].status,'indeterminate');
  await new BackgroundWorker(f.config,{executeArm:childRunner}).runOnce();
  assert.equal(invocationCount(f.invocationLog),1);assert.equal(f.store.read().active,f.initial);
});
