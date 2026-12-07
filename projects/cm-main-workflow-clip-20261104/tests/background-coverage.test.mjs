// Native controller probes on explicitly synthetic frozen fixtures. No models or GUI.
import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {BackgroundWorker} from '../lib/background.mjs';
import {ExperienceStore} from '../lib/experience-store.mjs';
import {sourceLock} from '../lib/source-lock.mjs';
import {probeCoverage,collaborationSemantics,coverageDigest} from '../lib/coverage.mjs';
import {experienceId,configId} from '../yz_source/src/collaboration-experience.mjs';
import {writeCoverageFixture} from './fixtures/coverage-fixture.mjs';

const ROOT=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const hash=bytes=>createHash('sha256').update(bytes).digest('hex');
const write=(file,value)=>{fs.mkdirSync(path.dirname(file),{recursive:true});fs.writeFileSync(file,JSON.stringify(value));return file;};
const read=file=>JSON.parse(fs.readFileSync(file));
const content={condition:'A dialog prerequisite is unclear',avoid_when:'The prerequisite has been observed',
  lesson:'Check the prerequisite and share the result',roles:{planner:'Describe the prerequisite',solver:'Inspect the prerequisite',monitor:'Report the visible result'},signals:['dialog']};
const lesson={id:experienceId(content),...content};
const ver=(experiences,id)=>({id,policy_id:configId(experiences),experiences});
function temp(t) {fs.mkdirSync(path.join(ROOT,'.test-tmp'),{recursive:true});const dir=fs.mkdtempSync(path.join(ROOT,'.test-tmp','coverage-'));t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));return dir;}
function suite(dir,instruction='Check dialog prerequisite') {
  const local_cases=['normal','failure'].map(kind=>({kind,case_id:kind,...writeCoverageFixture(path.join(dir,kind),{taskId:'heldout-'+kind,instruction})}));
  const value={schema_version:1,local_cases,task_cases:[{case_id:'task',task_id:'heldout-task'}]};
  write(path.join(dir,'suite.json'),value);return value;
}
function propose(store,dir) {
  const source={taskId:'synthetic-training',halted:'unit terminal',events:[{type:'role_applied',role:'planner',step:0},{type:'halt',reason:'unit terminal',step:0}],evidence:{}};
  // Fabricated analysis attestation is confined to this disposable test store.
  const meta=store.ingest(JSON.stringify(source),'production_snapshot');
  const response={experiences:[{...lesson,sources:[{task_id:source.taskId,snapshot_sha256:meta.snapshot_sha256,event_indices:[0],evidence_ids:[],outcome:'unknown'}]}],retire_ids:[],reason:'unit coverage test'};
  const request={unit_fixture:true,messages:[{role:'user',content:JSON.stringify({source_sha256:meta.snapshot_sha256,task:{taskId:source.taskId},events:source.events.map((value,index)=>({value,index})),evidence:[],existing_experiences:[]})}]};
  const request_path=write(path.join(dir,'analysis-request.json'),request),response_path=write(path.join(dir,'analysis-response.json'),response);
  return store.propose({source_sha256:meta.snapshot_sha256,...response,analysis:{provenance:'real_model',request_path,response_path,request_sha256:hash(fs.readFileSync(request_path)),response_sha256:hash(fs.readFileSync(response_path))}});
}
function workerFixture(t,instruction) {
  const dir=temp(t),value=suite(dir,instruction),registry=path.join(dir,'registry'),store=new ExperienceStore(registry);store.init(sourceLock(ROOT).sha256);propose(store,dir);
  return {dir,store,suite:value,config:{schema_version:1,registry,workspace:path.join(dir,'worker'),suite:path.join(dir,'suite.json'),
    python:'python',node:process.execPath,budget_cny:1,per_case_budget_cny:.1,max_jobs:2,poll_seconds:1,case_timeout_seconds:30,cost_ratio_limit:1,allow_live:true}};
}
function probeOptions(dir,value,baseline,candidate) {
  return {baseline,candidate,runtime_sha256:sourceLock(ROOT).sha256,suite_sha256:hash(fs.readFileSync(path.join(dir,'suite.json'))),
    input_manifest:[],local_cases:value.local_cases,base_dir:dir,node:process.execPath,python:'python',output_dir:path.join(dir,'probe')};
}

test('zero exposure and identical semantic inputs block all paid arms and preserve active',async t=>{
  const f=workerFixture(t,'Calculate the total of the visible spreadsheet values'),initial=f.store.read().active;let paid=0;
  const worker=new BackgroundWorker(f.config,{executeArm:async()=>{paid++;throw Error('must never launch');}});
  const state=await worker.runOnce(),job=Object.values(state.jobs)[0];
  assert.equal(job.status,'blocked_coverage');assert.match(job.reason,/quality is unmeasured/);
  assert.equal(paid,0);assert.equal(state.spent_cny,0);assert.equal(state.reserved_cny,0);assert.equal(job.attempts.length,0);
  assert.equal(f.store.read().active,initial);assert.equal(Object.keys(f.store.read().reports).length,0);
  const file=path.join(f.config.workspace,'jobs',job.id,job.coverage.path),report=read(file);
  assert.equal(hash(fs.readFileSync(file)),job.coverage.sha256);
  assert.equal(report.reason_code,'suite_does_not_expose_candidate_change');assert.equal(report.runtime_sha256,state.runtime_sha256);
  assert.equal(report.suite_sha256,state.suite_sha256);assert.equal(report.input_manifest_sha256,coverageDigest(state.input_manifest));
  assert.ok(report.cases.every(c=>c.baseline.experience_count===0&&c.candidate.experience_count===0&&c.baseline.semantic_sha256===c.candidate.semantic_sha256));
  await worker.runOnce();assert.equal(paid,0);
});

test('bookkeeping identifiers alone do not count as coverage',()=>{
  const context=(version,exposure,id,handoff)=>({payload:{collaboration:{version_id:version,exposure_id:exposure,
    experiences:[{id,condition:'condition',avoid_when:'avoid',lesson:'lesson',instruction:'instruction'}],
    incoming_handoffs:[{experience_id:id,handoff_id:handoff,version_id:version,exposure_id:exposure,role:'planner',handoff:'Inspect the visible prerequisite',status:'requires_recheck',evidence_ids:[],verified:false}]}}});
  assert.deepEqual(collaborationSemantics(context('old','old-exposure','old-id','old-handoff')),collaborationSemantics(context('new','new-exposure','new-id','new-handoff')));
  const changed=context('new','new-exposure','new-id','new-handoff');changed.payload.collaboration.incoming_handoffs[0].handoff='Check the observed rejection';
  assert.notDeepEqual(collaborationSemantics(context('old','old-exposure','old-id','old-handoff')),collaborationSemantics(changed));
});

test('native version changes with the same delivered lesson remain uncovered',async t=>{
  const dir=temp(t),value=suite(dir),other={...content,signals:['unrelated-impossible-signal']};
  const report=await probeCoverage(probeOptions(dir,value,ver([lesson],'old'),ver([lesson,{...other,id:experienceId(other)}],'new')));
  assert.equal(report.covered,false);assert.equal(report.reason_code,'suite_does_not_expose_candidate_change');
  assert.ok(report.cases.every(c=>c.baseline.experience_count===1&&c.candidate.experience_count===1&&c.baseline.semantic_sha256===c.candidate.semantic_sha256));
});

test('retiring a retrieved experience and its handoff is a real semantic difference',async t=>{
  const dir=temp(t),value=suite(dir);
  for(const row of value.local_cases) {
    const file=path.join(row.fixture_dir,'controller.json'),state=read(file);
    state.collaboration={next_exposure:1,next_handoff:2,exposures:{},actions:[],handoffs:[{experience_id:lesson.id,handoff_id:'CH1',role:'planner',decision:'recheck',reason:'Unit observed uncertainty',handoff:'Inspect the prerequisite',evidence_ids:[],frame_id:state.current,route_id:state.planner.active,step:state.step}]};
    write(file,state);const freezeFile=path.join(row.fixture_dir,'freeze.json'),freeze=read(freezeFile);freeze.files['controller.json']=hash(fs.readFileSync(file));write(freezeFile,freeze);
  }
  const report=await probeCoverage(probeOptions(dir,value,ver([lesson],'old'),ver([],'new')));
  assert.equal(report.covered,true);assert.ok(report.cases.every(c=>c.baseline.experience_count===1&&c.baseline.handoff_count===1&&c.candidate.experience_count===0&&c.candidate.handoff_count===0));
});

test('a native semantic difference continues into the existing evaluator flow',async t=>{
  const f=workerFixture(t);let paid=0;
  const state=await new BackgroundWorker(f.config,{executeArm:async file=>{paid++;write(path.join(path.dirname(file),'accounting.json'),{settled:true,cost:0,calls:0});return {exit_code:1};}}).runOnce();
  const job=Object.values(state.jobs)[0];assert.equal(paid,1);assert.equal(job.coverage.covered,true);assert.equal(job.status,'failed');assert.match(job.reason,/did not finish/);
});

test('Monitor with planner_contract enabled passes native original-request preflight without model calls',async t=>{
  const dir=temp(t),value=suite(dir);
  for(const row of value.local_cases)Object.assign(row,writeCoverageFixture(row.fixture_dir,{taskId:row.task_id,role:'monitor',config:{planner_contract:true}}));
  write(path.join(dir,'suite.json'),value);
  const options=probeOptions(dir,value,ver([],'old'),ver([lesson],'new')),report=await probeCoverage(options);
  assert.equal(report.covered,true);assert.equal(report.paid_calls,0);
  for(const row of report.cases)for(const arm of ['baseline','candidate']) {
    const artifacts=row[arm].preflight;
    const equivalent=read(path.join(options.output_dir,artifacts['request-equivalence.json'].path));
    const result=read(path.join(options.output_dir,artifacts['preflight-result.json'].path));
    assert.equal(equivalent.matched,true);assert.equal(result.model_calls,0);assert.equal(result.gui_actions,0);
  }
  assert.ok(value.local_cases.every(row=>read(path.join(row.fixture_dir,'config.json')).planner_contract===true));
});

test('missing frozen input or unsupported role blocks despite a covered companion case',async t=>{
  for(const problem of ['missing','unsupported','unsupported_stage','hash']) {
    const f=workerFixture(t);let paid=0;
    if(problem==='missing')fs.unlinkSync(path.join(f.suite.local_cases[1].fixture_dir,'freeze.json'));
    else if(problem==='unsupported'){f.suite.local_cases[1].role='solver';write(f.config.suite,f.suite);}
    else if(problem==='unsupported_stage'){f.suite.local_cases[1].stage='contract';write(f.config.suite,f.suite);}
    else fs.appendFileSync(path.join(f.suite.local_cases[1].fixture_dir,'controller.json'),' ');
    const state=await new BackgroundWorker(f.config,{executeArm:async()=>{paid++;}}).runOnce(),job=Object.values(state.jobs)[0];
    assert.equal(paid,0);assert.equal(job.status,'blocked_coverage');assert.equal(job.coverage.reason_code,'unverifiable_local_input');
    const report=read(path.join(f.config.workspace,'jobs',job.id,job.coverage.path));assert.equal(report.cases[0].covered,true);assert.equal(report.cases[1].status,'unverifiable_input');
  }
});

test('coverage artifacts cannot be changed between paid arms',async t=>{
  const f=workerFixture(t);let paid=0;
  // Reuse the established subprocess fixture so the first paid boundary settles.
  const {execFile}=await import('node:child_process');
  f.suite.local_cases.forEach(c=>{c.unit_fixture=true;c.invocation_log=path.join(f.dir,'calls.jsonl');});write(f.config.suite,f.suite);
  const state=await new BackgroundWorker(f.config,{executeArm:async file=>{
    paid++;await new Promise((resolve,reject)=>execFile(process.execPath,[path.join(ROOT,'tests/fixtures/background-evaluator.mjs'),file],{windowsHide:true},error=>error?reject(error):resolve()));
    const jobDir=path.dirname(path.dirname(file));fs.appendFileSync(path.join(jobDir,'coverage','0-baseline-context.json'),' ');return {exit_code:0};
  }}).runOnce();
  assert.equal(paid,1);const job=Object.values(state.jobs)[0];assert.equal(job.status,'failed');assert.match(job.reason,/coverage context changed/);
});

test('a broken later original request or role boundary blocks the earlier valid case before any paid call',async t=>{
  for(const problem of ['original_shape','nonintervention','expect','converter','observation_sync']) {
    const f=workerFixture(t),row=f.suite.local_cases[1];let paid=0;
    const freezeFile=path.join(row.fixture_dir,'freeze.json'),freeze=read(freezeFile);
    const change=(name,value)=>{const file=write(path.join(row.fixture_dir,name),value);freeze.files[name]=hash(fs.readFileSync(file));};
    if(problem==='original_shape')change('original-request.json',{messages:[]});
    else if(problem==='nonintervention') {
      const request=read(path.join(row.fixture_dir,'original-request.json'));request.model='different-frozen-model';change('original-request.json',request);
    }else if(problem==='expect')delete row.expect;
    else if(problem==='converter')row.role='planner';
    else change('agent-state.json',{observation_sync:{source_sha256:'0'.repeat(64)}});
    write(freezeFile,freeze);write(f.config.suite,f.suite);
    const state=await new BackgroundWorker(f.config,{executeArm:async()=>{paid++;throw Error('must not launch');}}).runOnce();
    const job=Object.values(state.jobs)[0];assert.equal(paid,0,problem);assert.equal(state.spent_cny,0);assert.equal(state.reserved_cny,0);
    assert.equal(job.status,'blocked_coverage',problem);assert.equal(job.coverage.reason_code,'unverifiable_local_input');
    const report=read(path.join(f.config.workspace,'jobs',job.id,job.coverage.path));
    assert.equal(report.cases[0].covered,true,problem);assert.equal(report.cases[1].status,'unverifiable_input',problem);
    assert.match(report.cases[1].reason,/original request shape|non-intervention input mismatch|expected-result|Converter|synchronization/);
  }
});
