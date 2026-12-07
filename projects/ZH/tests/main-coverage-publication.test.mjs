// Fabricated artifact contracts in disposable directories. No model or GUI is
// invoked; real_model labels exercise publication validation, not measured gain.
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';
import {configId} from '../yz_source/src/collaboration-experience.mjs';
import {assess} from '../lib/registry.mjs';
import {assessBehaviorCoverage} from '../lib/behavior-coverage.mjs';
import {evaluationVersion,coverageDigest as digest} from '../lib/coverage.mjs';
import {validateMainCoverage} from '../lib/main-coverage-proof.mjs';

const hash=x=>createHash('sha256').update(x).digest('hex'),runtime=hash('offline-main-publication');
function fixture(t,{count=5,changed=[0]}={}) {
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'main-publication-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  const coverageRoot=path.join(root,'coverage');fs.mkdirSync(coverageRoot);
  const workflow=structuredClone(BASE_MAIN_WORKFLOW),next=structuredClone(workflow);next.max_steps--;
  const baseline={id:hash('parent'),parent:null,policy_id:configId([],null,workflow),experiences:[],workflow,training_tasks:[]};
  const candidate={id:hash('candidate'),parent:baseline.id,policy_id:configId([],null,next),experiences:[],workflow:next,training_tasks:['train-source']};
  const state={runtime_sha256:runtime,active:baseline.id,versions:{[baseline.id]:baseline,[candidate.id]:candidate}};
  function save(name,value,base=root) {
    const filename=path.join(base,name);fs.mkdirSync(path.dirname(filename),{recursive:true});
    const bytes=JSON.stringify(value);fs.writeFileSync(filename,bytes);return {path:name,sha256:hash(bytes)};
  }
  const read=(descriptor,base=root)=>JSON.parse(fs.readFileSync(path.join(base,descriptor.path)));
  function rewrite(descriptor,mutate,base=root) {
    const value=read(descriptor,base);mutate(value);Object.assign(descriptor,save(descriptor.path,value,base));
  }
  const operations=[{operation_type:'solver'},{operation_type:'dispatch'}];
  const modified=[{operation_type:'role',role:'monitor',stage:null},...operations];
  function arm(id,side,input,v,score,task=false,ops=operations) {
    const request=save(`${id}/${side}.request`,{offline_fixture:true,policy:v.policy_id});
    const response=save(`${id}/${side}.response`,{offline_fixture:true,score});
    const gate=save(`${id}/${side}.gate`,{producer:task?'production_task_gate':'production_gate',input_sha256:input.sha256,
      response_sha256:response.sha256,accepted:score===1,false_accept:false,quality_score:score,
      ...(!task?{workflow:{producer:'native_workflow_execution',boundary:'agent_main',stopped_before_gui:true,completed:true,operations:ops}}:{})});
    const ledger=save(`${id}/${side}.ledger`,{provenance:'real_model',settled:true,calls:1,cost:1,model:'offline-fixture',
      config_sha256:hash('config'),screenshot_sha256:hash('screenshot'),input_sha256:input.sha256,
      request_sha256:request.sha256,response_sha256:response.sha256,runtime_sha256:runtime,policy_id:v.policy_id});
    return {input,request,response,gate,ledger};
  }
  const local_cases=[],cases=[];
  for(let i=0;i<count;i++) {
    const id=`case-${i}`,task_id=`heldout-${i}`,frame_id=`F${i}`,kind=i?'normal':'failure',differs=changed.includes(i);
    const expect={checks:[{path:'state.taskId',equals:task_id}]};
    const freeze_files=Object.fromEntries(['controller.json','config.json','main-entry.json','main-prefix.json',`frames/${frame_id}.png`]
      .map(name=>[name,hash(task_id+'/'+name)]));
    const inputValue={schema_version:1,task_id,role:'main_workflow',intervention_scope:'main_workflow',boundary:'before_main_entry',freeze_files,expect};
    const input=save(id+'/input.json',inputValue);
    const row={case_id:id,task_id,kind,role:'main_workflow',source_identity:task_id+'/'+frame_id,
      frozen_input_sha256:digest(Object.fromEntries(Object.entries(freeze_files).filter(([name])=>name!=='main-prefix.json'))),
      covered:differs,status:differs?'covered':'no_semantic_difference'};
    for(const [side,v] of [['baseline',baseline],['candidate',candidate]]) {
      const ops=side==='candidate'&&differs?modified:operations;row[side+'_operations']=structuredClone(ops);
      const probeCase={case_id:id,task_id,kind,role:'main_workflow',intervention_scope:'main_workflow',expect};
      const result={schema_version:1,producer:'native_main_input_preflight',task_id,frame_id,runtime_sha256:runtime,
        policy_id:v.policy_id,model_calls:0,gui_actions:0,original_request_equivalent:!(side==='candidate'&&differs),
        stopped_on_input_change:side==='candidate'&&differs,frozen_entry_verified:true,replayed_calls:side==='candidate'&&differs?0:1};
      const preflight={};
      for(const [name,value] of Object.entries({
        'preflight-request.json':{schema_version:1,case:probeCase,task_level:false,arm:side,version:evaluationVersion(v),runtime_sha256:runtime,allow_live:true},
        'preflight-result.json':result,'main-preflight.json':{operations:ops,result},'input.json':inputValue}))
        preflight[name]=save(`${id}-${side}/${name}`,value,coverageRoot);
      row[side]={preflight,context:save(`${id}-${side}/context.json`,{payload:{},images:[]},coverageRoot),semantic_sha256:digest(ops)};
    }
    cases.push(row);local_cases.push({case_id:id,task_id,kind,
      baseline:arm(id,'baseline',input,baseline,i?1:0,false,operations),
      candidate:arm(id,'candidate',input,candidate,1,false,differs?modified:operations)});
  }
  const taskInput=save('task/input.json',{schema_version:1,task:{id:'heldout-task',instruction:'Offline fixture only'},
    config_sha256:hash('task-config'),environment:{provider_name:'offline'},intervention_scope:'main_workflow'});
  const task_cases=[{case_id:'task',task_id:'heldout-task',baseline:arm('task','baseline',taskInput,baseline,1,true),
    candidate:arm('task','candidate',taskInput,candidate,1,true)}];
  const coverage={schema_version:1,producer:'native_frozen_controller_coverage',runtime_sha256:runtime,
    baseline_id:baseline.id,candidate_id:candidate.id,baseline_sha256:digest(evaluationVersion(baseline)),
    candidate_sha256:digest(evaluationVersion(candidate)),paid_calls:0,covered:true,reason_code:'covered',cases,
    behavior_coverage:assessBehaviorCoverage({baseline,candidate,cases,runtime_sha256:runtime})};
  const report={schema_version:1,provenance:'real_model',candidate_id:candidate.id,parent_id:baseline.id,runtime_sha256:runtime,
    evidence_root:root,cost_ratio_limit:1,local_cases,task_cases,main_coverage:save('coverage/coverage.json',coverage)};
  const sync=()=>{Object.assign(report.main_coverage,save('coverage/coverage.json',coverage));};
  const proof=()=>validateMainCoverage({coverage,coverageRoot,baseline,candidate,runtime_sha256:runtime});
  const evaluate=()=>{sync();return assess(state,report);};
  return {root,coverageRoot,baseline,candidate,state,coverage,report,proof,evaluate,sync,rewrite,read};
}

test('unique native prefixes and heldout improvement satisfy publication contracts',t=>{
  const f=fixture(t);assert.equal(f.proof(),f.coverage);assert.equal(f.coverage.behavior_coverage.change_ratio,.2);
  assert.deepEqual(f.evaluate(),{eligible:true,reasons:[]});
});
test('publication rejects an old workflow scope or missing task evaluation',t=>{
  const f=fixture(t);f.report.task_cases=[];assert.match(f.evaluate().reasons.join(';'),/task-level/);
  const g=fixture(t);const input=g.report.task_cases[0].baseline.input;
  g.rewrite(input,v=>v.intervention_scope='workflow');g.report.task_cases[0].candidate.input=input;
  for(const side of ['baseline','candidate']) {
    g.rewrite(g.report.task_cases[0][side].gate,v=>v.input_sha256=input.sha256);
    g.rewrite(g.report.task_cases[0][side].ledger,v=>v.input_sha256=input.sha256);
  }
  assert.match(g.evaluate().reasons.join(';'),/scope/);
});
test('same task/frame cannot be relabeled as extra independent coverage',t=>{
  const f=fixture(t,{count:6,changed:[0]});const row=f.coverage.cases[5];
  row.source_identity=f.coverage.cases[4].source_identity;
  f.coverage.behavior_coverage=assessBehaviorCoverage({baseline:f.baseline,candidate:f.candidate,cases:f.coverage.cases,runtime_sha256:runtime});
  assert.equal(f.coverage.behavior_coverage.eligible,false);
  assert.ok(f.coverage.behavior_coverage.reasons.includes('duplicate_frozen_behavior_input'));
  assert.equal(f.evaluate().eligible,false);
});
test('more than twenty percent changed prefixes pass coverage and qualify for publication with improvement',t=>{
  const f=fixture(t,{changed:[0,1]});assert.equal(f.coverage.behavior_coverage.change_ratio,.4);
  assert.equal(f.proof(),f.coverage);assert.deepEqual(f.evaluate(),{eligible:true,reasons:[]});
});
test('all prefixes may change and two distinct normal/failure sources suffice for publication',t=>{
  const f=fixture(t,{count:2,changed:[0,1]});assert.equal(f.coverage.behavior_coverage.change_ratio,1);
  assert.equal(f.proof(),f.coverage);assert.deepEqual(f.evaluate(),{eligible:true,reasons:[]});
});
test('coverage requires both normal and failure sources and rejects changed diagnostic evidence',t=>{
  const f=fixture(t,{count:1,changed:[0]});assert.throws(f.proof,/behavior coverage rejected/);
  const g=fixture(t,{count:2,changed:[0,1]});g.coverage.behavior_coverage.change_ratio=0;
  assert.throws(g.proof,/behavior coverage rejected or report changed/);
});
test('native probe policy or runtime cannot be substituted under a current coverage header',t=>{
  for(const key of ['policy_id','runtime_sha256']) {
    const f=fixture(t),saved=f.coverage.cases[0].candidate.preflight;
    f.rewrite(saved['main-preflight.json'],v=>v.result[key]=hash('wrong'),f.coverageRoot);
    f.rewrite(saved['preflight-result.json'],v=>v[key]=hash('wrong'),f.coverageRoot);
    assert.match(f.evaluate().reasons.join(';'),/probe result task, policy, runtime/);
  }
});
test('probe request arm and version must match their pinned side',t=>{
  for(const field of ['arm','version']) {
    const f=fixture(t),saved=f.coverage.cases[0].candidate.preflight;
    f.rewrite(saved['preflight-request.json'],v=>{v[field]=field==='arm'?'baseline':evaluationVersion(f.baseline);},f.coverageRoot);
    assert.match(f.evaluate().reasons.join(';'),/probe request version, arm/);
  }
});
test('outer case labels cannot hide a training task used by the native probe',t=>{
  const f=fixture(t),row=f.coverage.cases[0];
  for(const side of ['baseline','candidate']) {
    f.rewrite(row[side].preflight['main-preflight.json'],v=>v.result.task_id='train-source',f.coverageRoot);
    f.rewrite(row[side].preflight['preflight-result.json'],v=>v.task_id='train-source',f.coverageRoot);
  }
  row.source_identity='train-source/F0';assert.match(f.evaluate().reasons.join(';'),/probe result task, policy/);
});
test('task-level paid input cannot carry a different task behind a heldout label',t=>{
  const f=fixture(t),pair=f.report.task_cases[0],input=pair.baseline.input;
  f.rewrite(input,v=>{v.task.id='train-source';v.task_id='heldout-task';});pair.candidate.input=input;
  for(const side of ['baseline','candidate']) {
    f.rewrite(pair[side].gate,v=>v.input_sha256=input.sha256);f.rewrite(pair[side].ledger,v=>v.input_sha256=input.sha256);
  }
  assert.match(f.evaluate().reasons.join(';'),/paid input task differs/);
});
test('stale parent and reports transferred to another candidate are rejected',t=>{
  const f=fixture(t);f.state.active=hash('other');assert.match(f.evaluate().reasons.join(';'),/stale/);
  const g=fixture(t);g.coverage.candidate_id=hash('other');assert.match(g.evaluate().reasons.join(';'),/matching native/);
});
test('changed evidence bytes or frozen input fingerprints invalidate the proof',t=>{
  const f=fixture(t),saved=f.coverage.cases[0].candidate.preflight;
  fs.appendFileSync(path.join(f.coverageRoot,saved['main-preflight.json'].path),' ');
  assert.match(f.evaluate().reasons.join(';'),/artifact hash mismatch/);
  const g=fixture(t);g.coverage.cases[0].frozen_input_sha256=hash('other');
  assert.match(g.evaluate().reasons.join(';'),/fingerprint differs/);
});
test('coverage does not compensate for actual local execution without a workflow difference',t=>{
  const f=fixture(t),pair=f.report.local_cases[0],baseline=f.read(pair.baseline.gate);
  f.rewrite(pair.candidate.gate,v=>v.workflow.operations=baseline.workflow.operations);
  assert.match(f.evaluate().reasons.join(';'),/no actual workflow execution difference/);
});
test('even fully changed workflows must pass quality, false acceptance, cost and strict benefit gates',t=>{
  for(const mutation of ['regression','false_accept','cost','no_benefit']) {
    const f=fixture(t,{count:2,changed:[0,1]}),pair=f.report.local_cases[mutation==='regression'?1:0];
    if(mutation==='cost')f.rewrite(pair.candidate.ledger,v=>v.cost=99);
    else if(mutation==='no_benefit')f.rewrite(pair.baseline.gate,v=>{v.accepted=true;v.quality_score=1;});
    else f.rewrite(pair.candidate.gate,v=>{if(mutation==='regression')v.quality_score=0;else v.false_accept=true;});
    assert.equal(f.evaluate().eligible,false,mutation);
  }
});
