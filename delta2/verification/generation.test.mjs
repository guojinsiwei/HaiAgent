import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdtempSync,mkdirSync,readFileSync,rmSync,writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {seedWorkflow,readWorkflow} from '../src/workflow.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {runGeneration} from '../evolution/generation.mjs';
import {loadTraining} from '../evolution/propose.mjs';

const training = loadTraining(fileURLToPath(new URL('./historical-train.json',import.meta.url)));
function write(dir,name,value) {
  const file = path.join(dir,name);
  mkdirSync(path.dirname(file),{recursive:true});
  writeFileSync(file, name.endsWith('.jsonl') ? value.map(row=>JSON.stringify(row)).join('\n') : JSON.stringify(value));
}

// Archive fixture only. The genuine proposal, registration and assessor all
// run here; the supplied host callback substitutes for paid benchmark execution.
function recordTrial(root, request) {
  const {arm,taskId,runKey,validationId,workflowId,programPath} = request;
  const {workflow,id} = readWorkflow(programPath);
  assert.equal(id,workflowId);
  assert.deepEqual(Object.keys(JSON.parse(readFileSync(programPath,'utf8'))).sort(),['id','workflow']);
  const campaign = path.join(root,'host',arm), folder = taskId+'__'+arm;
  const trial = path.join(campaign,'jobs',arm,folder), live = path.join(trial,'agent/live');
  const model = 'fixture-model', endpoint = 'fixture-endpoint', reward = arm === 'parent' ? 0 : 1;
  write(campaign,'protocol.json',{benchmark:'fixture',commit:'v1',model,endpoint,temperature:0,
    thinking:false,cross_task_memory:false});
  write(campaign,'budget-profile.json',{model,endpoint,requests_per_task:100,tools_per_task:100,solver_seconds:800,
    task_limit_microcny:50000000,input_ceiling_tokens:64000,max_output_tokens:8000,provider_billed_output_reservation_tokens:8000});
  write(trial,'result.json',{task_name:taskId,trial_name:folder,task_checksum:'test-checksum',exception_info:null,
    finished_at:'2026-12-10',verifier_result:{rewards:{reward}}});
  write(trial,'verifier/reward.txt',reward);
  write(trial,'lifecycle.json',{attempt_id:runKey,stage:'cleanup_succeeded',failures:[]});
  write(trial,'agent/image-check.json',{signature:{images:{main:['fixture-image']}}});
  write(live,'agent-exit.json',{attempt_id:runKey,exit_code:0});
  write(live,'algorithm-identity.json',{request_limit:100,tool_limit:100,solver_seconds:800,per_task_cny:50,
    source_sha256:createHash('sha256').update(readFileSync(new URL('../src/full-integration.mjs',import.meta.url))).digest('hex')});
  const pin = {workflowId,taskId,validationId,baseConfigId:'example',...workflowSourceIdentity()};
  write(live,'kz/session.json',{session:runKey,configId:workflowId,workflowPin:pin});
  const trigger = Object.keys(workflow.branches)[0] ?? 'repeated_observation_loop';
  const nodes = workflow.branches[trigger] ?? ['plan'];
  const events = [{event:'delta2_workflow_loaded',...pin},{event:'semantic_planner_started',trigger:{kind:trigger}}];
  for (const node of nodes) {
    const role = node === 'plan' ? 'semantic_planner' : 'delta2_'+node;
    events.push({event:'request_admitted',role},{event:'request_completed',role,completed:true});
  }
  events.push({event:'delta2_workflow_executed',workflowId,trigger,nodes,routeId:'D2',revision:2},
    {event:'semantic_route_switched',source:'planner',to:'D2',revision:2,trigger:{kind:trigger}},
    {event:'semantic_route_action',route_id:'D2',callId:'tool-1',tool:'read'},
    {event:'outcome',callId:'tool-1',evidence:{semanticRoute:'D2',callId:'tool-1',id:'E2',complete:true,executed:true}},
    {event:'semantic_route_observation',route_id:'D2',callId:'tool-1',evidence_id:'E2',complete:true});
  write(live,'kz/session.jsonl',events.map(e=>({...e,session:runKey})));
  write(live,'route.jsonl',nodes.map(lease=>({event:'request',lease,model})));
  write(live,'gpt-settlement.jsonl',nodes.map(lease=>({lease,model,status:'completed',
    provider_usage:{input_tokens:30,output_tokens:20,total_tokens:50}})));
  return trial;
}

test('a response lost after dispatch resumes the same physical run; only programs reach the host', async t => {
  const root = mkdtempSync(path.join(tmpdir(),'delta2-generation-'));
  t.after(()=>rmSync(root,{recursive:true,force:true}));
  const started = new Map(), calls = [];
  let loseReply = true;
  const options = {directory:root,training,taskIds:['heldout-a','heldout-b'],runOrResume:async request => {
    assert.deepEqual(Object.keys(request).sort(),['arm','programPath','runKey','taskId','validationId','workflowId']);
    const generation = path.resolve(request.programPath,'../../..');
    const roster = JSON.parse(readFileSync(path.join(generation,'roster','record.json'),'utf8'));
    assert.equal(roster.validationId,request.validationId);
    calls.push([request.arm,request.taskId,request.runKey]);
    if (!started.has(request.runKey)) started.set(request.runKey,recordTrial(root,request));
    if (request.arm === 'candidate' && loseReply) {loseReply=false; throw Error('lost host response');}
    return started.get(request.runKey);
  }};
  await assert.rejects(runGeneration(options),/lost host response/);
  const finished = await runGeneration(options);
  assert.equal(started.size,4);
  assert.equal(calls[1][2],calls[2][2]);
  assert.deepEqual(calls.map(c=>c[0]),['parent','candidate','candidate','candidate','parent']);
  assert.equal(finished.reason,'official_score_improved');
  assert.equal(finished.nextParent.stage,'active');
  assert.deepEqual(finished.nextParent.validationTaskIds,options.taskIds);
  const repeated = await runGeneration({...options,runOrResume:()=>{throw Error('duplicate dispatch');}});
  assert.deepEqual(repeated.nextParent,finished.nextParent);
});

test('insufficient training support preserves the same parent without running either arm', async () => {
  const parent = seedWorkflow();
  const completed = await runGeneration({parent,training:{split:'train',runs:[]},taskIds:['sample'],directory:tmpdir(),
    runOrResume:()=>{throw Error('unexpected dispatch');}});
  assert.equal(completed.nextParent,parent);
  assert.equal(completed.reason,'no_supported_mutation');
});
