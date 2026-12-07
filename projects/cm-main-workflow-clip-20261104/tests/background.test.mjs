// Disposable synthetic traces and fabricated provider attestations exercise control flow only.
import {test} from 'node:test';import assert from 'node:assert/strict';
import fs from 'node:fs';import path from 'node:path';import os from 'node:os';import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {BackgroundWorker,validateBackgroundConfig} from '../lib/background.mjs';
import {ExperienceStore} from '../lib/experience-store.mjs';import {sourceLock} from '../lib/source-lock.mjs';
import {experienceId} from '../yz_source/src/collaboration-experience.mjs';
import {writeCoverageFixture} from './fixtures/coverage-fixture.mjs';
const root=path.dirname(path.dirname(fileURLToPath(import.meta.url))),hash=x=>createHash('sha256').update(x).digest('hex');
function setup(t) {
 const dir=fs.mkdtempSync(path.join(root,'.test-tmp','background-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
 const registry=path.join(dir,'registry'),workspace=path.join(dir,'work'),suite=path.join(dir,'suite.json'),fixture=path.join(dir,'fixture');
 const local_cases=['normal','failure'].map(kind=>({case_id:kind,kind,...writeCoverageFixture(kind==='normal'?fixture:path.join(dir,'failure'),{taskId:kind})}));
 fs.writeFileSync(suite,JSON.stringify({schema_version:1,local_cases,task_cases:[{case_id:'task',...writeCoverageFixture(path.join(dir,'task'),{taskId:'task'})}]}));
 const store=new ExperienceStore(registry);store.init(sourceLock(root).sha256);
 const config={schema_version:1,registry,workspace,suite,python:'python',node:'node',budget_cny:10,per_case_budget_cny:1,max_jobs:10,poll_seconds:1,case_timeout_seconds:10,cost_ratio_limit:1,allow_live:true};
 return {dir,store,config,fixture};
}
function candidate(store,dir,{synthetic=false,task_id='training-task'}={}) {
 const snap={taskId:task_id,halted:'unit terminal',events:[{type:'role_applied',role:'planner',step:0},{type:'halt',reason:'unit terminal',step:0}],evidence:{}};
 const meta=store.ingest(JSON.stringify(snap),synthetic?'synthetic':'production_snapshot');
 const content={condition:'When dialog prerequisites are unclear',avoid_when:'When the current state establishes the prerequisite',lesson:'Make the missing prerequisite visible to teammates',roles:{planner:'State the prerequisite',solver:'Inspect the prerequisite',monitor:'Report the prerequisite result'},signals:['dialog']};
 const record={id:experienceId(content),...content,sources:[{task_id,snapshot_sha256:meta.snapshot_sha256,evidence_ids:[],event_indices:[0],outcome:'unknown'}]};
 const response={experiences:[record],retire_ids:[],reason:'unit case'};
 const request={unit_fixture:true,messages:[{role:'user',content:JSON.stringify({source_sha256:meta.snapshot_sha256,task:{taskId:task_id},events:snap.events.map((value,index)=>({value,index})),evidence:[],existing_experiences:[]})}]};
 const request_path=path.join(dir,'request.json'),response_path=path.join(dir,'response.json');fs.writeFileSync(request_path,JSON.stringify(request));fs.writeFileSync(response_path,JSON.stringify(response));
 return store.propose({source_sha256:meta.snapshot_sha256,...response,analysis:{provenance:synthetic?'synthetic':'real_model',request_sha256:hash(fs.readFileSync(request_path)),response_sha256:hash(fs.readFileSync(response_path)),request_path,response_path}});
}
test('configuration needs explicit budget, source paths and bounded time',()=>{
 assert.throws(()=>validateBackgroundConfig({schema_version:1}),/missing/);
});
test('idle and quarantined candidate scans do not launch evaluation',async t=>{
 const {store,dir,config}=setup(t);let calls=0;candidate(store,dir,{synthetic:true});
 const worker=new BackgroundWorker(config,{executeArm:async()=>{calls++;return {};}});
 const state=await worker.runOnce();assert.equal(calls,0);assert.deepEqual(state.jobs,{});
 assert.equal(fs.existsSync(path.join(config.workspace,'.worker.lock')),false);assert.equal(fs.existsSync(path.join(config.workspace,'worker-ready.json')),false);
});
test('training overlap is rejected before any paid process',async t=>{
 const {store,dir,config}=setup(t);candidate(store,dir,{task_id:'normal'});let calls=0;
 const state=await new BackgroundWorker(config,{executeArm:async()=>{calls++;}}).runOnce();
 assert.equal(calls,0);assert.equal(Object.values(state.jobs)[0].status,'rejected');assert.match(Object.values(state.jobs)[0].reason,/Training/);
});
test('allow_live false cannot start paid evaluation',async t=>{
 const {store,dir,config}=setup(t);candidate(store,dir);let calls=0;
 const state=await new BackgroundWorker({...config,allow_live:false},{executeArm:async()=>{calls++;}}).runOnce();
 assert.equal(calls,0);assert.equal(Object.values(state.jobs)[0].status,'failed');assert.equal(state.spent_cny,0);
});
test('running lock is not stolen; known dead local owner can be recovered',async t=>{
 const {config}=setup(t);fs.mkdirSync(config.workspace);
 const lock=path.join(config.workspace,'.worker.lock');fs.writeFileSync(lock,JSON.stringify({pid:process.pid,hostname:os.hostname(),token:'live'}));
 await assert.rejects(new BackgroundWorker(config).runOnce(),/another worker/);assert.equal(JSON.parse(fs.readFileSync(lock)).token,'live');
 fs.writeFileSync(lock,JSON.stringify({pid:2147483647,hostname:os.hostname(),token:'dead'}));
 await new BackgroundWorker(config).runOnce();assert.equal(fs.existsSync(lock),false);
});
test('foreign lock owner is never guessed dead',async t=>{
 const {config}=setup(t);fs.mkdirSync(config.workspace);fs.writeFileSync(path.join(config.workspace,'.worker.lock'),JSON.stringify({pid:2147483647,hostname:'another-host'}));
 await assert.rejects(new BackgroundWorker(config).runOnce(),/cannot be verified/);
});
test('budget cannot be reset by editing config in existing workspace',async t=>{
 const {config}=setup(t);await new BackgroundWorker(config).runOnce();
 await assert.rejects(new BackgroundWorker({...config,budget_cny:20}).runOnce(),/configuration/);
 assert.equal(fs.existsSync(path.join(config.workspace,'.worker.lock')),false);
});
test('frozen input drift blocks restart and does not consume funds',async t=>{
 const {config,fixture}=setup(t);await new BackgroundWorker(config).runOnce();fs.writeFileSync(path.join(fixture,'input.json'),'changed');
 await assert.rejects(new BackgroundWorker(config).runOnce(),/inputs changed/);
 assert.equal(new BackgroundWorker(config).status().spent_cny,0);
});
test('interrupted running arm retains reservation and is never replayed',async t=>{
 const {config,store,dir}=setup(t);candidate(store,dir);let calls=0;
 const worker=new BackgroundWorker(config,{executeArm:async()=>{calls++;throw Error('lost transport');}});
 let state=await worker.runOnce();const job=Object.values(state.jobs)[0];assert.equal(job.status,'indeterminate');assert.equal(state.reserved_cny,1);
 // Simulate crash before outcome was persisted, after durable reservation.
 job.status='running';job.attempts[0].status='running';fs.writeFileSync(worker.filename,JSON.stringify(state));
 state=await worker.runOnce();assert.equal(calls,1);assert.equal(Object.values(state.jobs)[0].status,'indeterminate');assert.equal(state.reserved_cny,1);assert.equal(state.requires_reconciliation,true);
 candidate(store,dir,{task_id:'training-second'});
 await worker.runOnce();assert.equal(calls,1,'other candidates cannot run while an orphan evaluation may still be alive');
});
test('corrupted persisted totals cannot reset paid accounting',async t=>{
 const {config}=setup(t);const worker=new BackgroundWorker(config);await worker.runOnce();
 const state=worker.status();state.reserved_cny=1;fs.writeFileSync(worker.filename,JSON.stringify(state));
 await assert.rejects(worker.runOnce(),/accounting totals differ/);
});
test('crash before reserving an arm reuses only the lone prelaunch request',async t=>{
 const {config,store,dir}=setup(t);candidate(store,dir);fs.mkdirSync(config.workspace);const stop=path.join(config.workspace,'stop-request.json');fs.writeFileSync(stop,'{}');
 const worker=new BackgroundWorker(config,{executeArm:async file=>{fs.writeFileSync(path.join(path.dirname(file),'accounting.json'),JSON.stringify({settled:true,cost:0,calls:0}));return {exit_code:1};}});
 const state=await worker.runOnce(),job=Object.values(state.jobs)[0],out=path.join(config.workspace,'jobs',job.id,'0-baseline');
 fs.mkdirSync(out);fs.writeFileSync(path.join(out,'runner-request.json'),'{}');fs.unlinkSync(stop);
 const next=await worker.runOnce();assert.equal(Object.values(next.jobs)[0].attempts.length,1);assert.equal(next.reserved_cny,0);
 assert.match(Object.values(next.jobs)[0].reason,/did not finish/);
});
test('preexisting cooperative stop keeps candidate queued without a model call',async t=>{
 const {config,store,dir}=setup(t);candidate(store,dir);fs.mkdirSync(config.workspace);fs.writeFileSync(path.join(config.workspace,'stop-request.json'),'{}');let calls=0;
 const state=await new BackgroundWorker(config,{executeArm:async()=>{calls++;}}).runOnce();assert.equal(calls,0);assert.equal(Object.values(state.jobs)[0].status,'queued');
});
