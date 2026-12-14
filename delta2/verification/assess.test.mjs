import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash, randomUUID} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {loadTraining, propose} from '../evolution/propose.mjs';
import {assess, validationId} from '../evolution/assess.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const parent = seedWorkflow();
const training = loadTraining(fileURLToPath(new URL('./historical-train.json', import.meta.url)));
const child = propose(parent, training);
const sha = file => createHash('sha256').update(readFileSync(file)).digest('hex');
const source = workflowSourceIdentity();
const sourceHash = sha(new URL('../src/full-integration.mjs',import.meta.url));
function write(dir, name, obj) {
  const file = path.join(dir, name);
  mkdirSync(path.dirname(file), {recursive:true});
  writeFileSync(file, name.endsWith('.jsonl') ? obj.map(r => JSON.stringify(r)).join('\n')+'\n' : JSON.stringify(obj));
}

function pairFixture(t, {tasks=['evaluation-b'], gpt=false, candidateRegresses=false, noAction=false,
    incomplete=false, unregistered=false, shuffledEvents=false, skipBranch=false, providerFailure=false,
    missingStage=false} = {}) {
  const dir = mkdtempSync(path.join(tmpdir(), 'delta2-validation-'));
  t.after(() => rmSync(dir, {recursive:true, force:true}));
  const rosterId = validationId(parent.id, child.id, tasks);
  const manifest = {schema:1, split:'validation', parentId:parent.id, candidateId:child.id,
    taskIds:tasks, validationId:rosterId, pairs:[]};
  for (const id of tasks) {
    const pair = {taskId:id};
    for (const [arm, workflow] of [['parent', parent],['candidate', child]]) {
      const newer = arm === 'candidate', campaign = path.join(dir, arm), trialName = id+'__'+arm;
      const root = path.join(campaign, 'jobs', arm, trialName), live = path.join(root, 'agent/live');
      pair[arm] = path.relative(dir,root);
      const model = gpt ? 'gpt-6.1-sol' : 'deepseek-flash';
      const endpoint = 'https://relay.example.test/v1', attempt = randomUUID();
      const tokens = newer ? 80 : 120;
      const nodes = workflow.workflow.branches[child.mutation.trigger] ?? ['plan'];
      const requests = nodes.map((_,i) => ({lease:randomUUID(), n:i === 0 ? tokens - nodes.length + 1 : 1}));
      const reward = newer && candidateRegresses ? 0 : 1;
      write(campaign,'protocol.json',{benchmark:'fixture', commit:'fixture-version', model, endpoint,
        temperature:null, thinking:true, cross_task_memory:false});
      write(campaign,'budget-profile.json',{model, endpoint, requests_per_task:400, tools_per_task:600,
        solver_seconds:7200, task_limit_microcny:50000000, input_ceiling_tokens:128000,
        max_output_tokens:16000,provider_billed_output_reservation_tokens:32000});
      write(root,'result.json',{task_name:id, trial_name:trialName, task_checksum:'checksum-'+id, finished_at:'2026-12-10',
        exception_info:null,verifier_result:{rewards:{reward}}});
      write(root,'verifier/reward.txt',reward);
      write(root,'lifecycle.json',{attempt_id:attempt,stage:'cleanup_succeeded',failures:[]});
      write(live,'agent-exit.json',{attempt_id:attempt,exit_code:0,stopped_by:null});
      write(root,'agent/image-check.json',{signature:{images:{main:['image@sha']}}});
      write(live,'algorithm-identity.json',{solver_seconds:7200, request_limit:400, tool_limit:600,
        per_task_cny:50, source_sha256:sourceHash});
      if (gpt) {
        write(live,'route.jsonl',requests.map(({lease})=>({event:'request',lease,model})));
        write(live,'gpt-settlement.jsonl',requests.map(({lease,n})=>({lease,model,status:'completed',
          provider_usage:{input_tokens:n-1,output_tokens:1,total_tokens:n}})));
      } else {
        const provider = requests.flatMap(({lease,n})=>[{event:'request',lease},
          {event:'settlement_attempt',lease,tokens:n,usage_known:true},{event:'settlement_accepted',lease}]);
        if (newer && providerFailure) provider.push({event:'request',lease:randomUUID()});
        write(live,'provider-events.jsonl',provider);
        write(live,'route.jsonl',requests.map(()=>({event:'request_shape',model})));
      }
      const pin = {workflowId:workflow.id, taskId:id, validationId:unregistered && newer ? null : rosterId,
        baseConfigId:'common',...source};
      const session = randomUUID(), routeId = 'D3', trigger = child.mutation.trigger;
      write(live,'kz/session.json',{session,configId:'pinned-'+workflow.id,workflowPin:pin});
      const dispatch = {event:'delta2_workflow_executed',workflowId:workflow.id,
        trigger,nodes,routeId,revision:2};
      const action = {event:'semantic_route_action',route_id:routeId,callId:'c1',tool:'read'};
      const events = [{event:'delta2_workflow_loaded',...pin},{event:'semantic_planner_started',trigger:{kind:trigger}}];
      for (const node of nodes) {
        const role = node === 'plan' ? 'semantic_planner' : 'delta2_'+node;
        events.push({event:'request_admitted',role});
        if (!(newer && missingStage && node === 'propose')) events.push({event:'request_completed',role,completed:true});
      }
      if (newer && shuffledEvents) events.push(action);
      if (!newer || !skipBranch) events.push(dispatch);
      events.push({event:'semantic_route_switched',source:'planner',trigger:{kind:trigger},revision:2,to:routeId});
      if (!newer || (!noAction && !shuffledEvents)) events.push(action);
      events.push({event:'outcome',callId:'c1',evidence:{id:'E1',callId:'c1',semanticRoute:routeId,
        executed:true,complete:true,nativeToolError:false}},
      {event:'semantic_route_observation',route_id:routeId,callId:'c1',evidence_id:'E1',complete:!(newer && incomplete)});
      write(live,'kz/session.jsonl',events.map(e => ({session,...e})));
    }
    manifest.pairs.push(pair);
  }
  return {dir,manifest,run:() => assess(parent,child,manifest,dir)};
}

test('complete registered Harbor pairs promote a measured graph; consumed validation tasks are excluded', t => {
  for (const gpt of [false,true]) {
    const v = pairFixture(t,{gpt,tasks:['heldout-z','heldout-b']}).run();
    assert.equal(v.reason,'same_scores_fewer_tokens');
    assert.equal(v.active.stage,'active');
    assert.equal(v.active.id,child.id);
    assert.deepEqual(v.active.validationTaskIds,['heldout-b','heldout-z']);
    assert.deepEqual(v.tokens,[240,160]);
    assert.ok(v.rows.every(row => row.observed));
  }
});

test('declines a score regression and branches without linked, completed native execution', t => {
  assert.equal(pairFixture(t,{candidateRegresses:true}).run().reason,'official_score_regressed');
  for (const flag of ['incomplete','noAction','skipBranch','shuffledEvents']) {
    const v = pairFixture(t,{[flag]:true}).run();
    assert.equal(v.reason,'changed_workflow_not_executed');
    assert.equal(v.active,null);
  }
});

test('roster and exposure were fixed before any run', t => {
  assert.throws(pairFixture(t,{unregistered:true}).run,/predeclared/);
  assert.throws(pairFixture(t,{tasks:[child.trainingTaskIds[0]]}).run,/overlaps/);
  const f = pairFixture(t,{tasks:['a','b']});
  f.manifest.pairs.pop();
  assert.throws(f.run,/roster/);
  f.manifest.taskIds.pop();
  f.manifest.validationId = validationId(parent.id,child.id,['a']);
  assert.throws(f.run,/not loaded/);
});

test('asserted totals, missing settlements and partial engineering failures cannot promote', t => {
  assert.throws(pairFixture(t,{providerFailure:true}).run,/settlement/);
  assert.throws(pairFixture(t,{missingStage:true}).run,/metered nodes/);
  const f = pairFixture(t), pair = f.manifest.pairs[0];
  const root = path.join(f.dir,pair.candidate), live = path.join(root,'agent/live');
  write(root,'verifier/reward.txt',0);
  assert.throws(f.run,/disagree/);
  write(root,'verifier/reward.txt',1);
  write(live,'provider-stop.json',{interrupted:true});
  assert.throws(f.run,/engineering/);
  assert.throws(() => assess(parent,child,{...f.manifest,pairs:[{taskId:pair.taskId,parent:{score:1},candidate:{score:1}}]},f.dir));
});

test('identical workflow, model, task and runtime constraints are enforced', t => {
  const f = pairFixture(t), pair = f.manifest.pairs[0];
  write(path.join(f.dir,pair.candidate),'agent/image-check.json',{signature:{images:{main:['different']}}});
  assert.throws(f.run,/unmatched model/);
  pair.candidate = pair.parent;
  assert.throws(f.run,/not loaded/);
});

test('a score gain counts on a trial that actually exercised the changed branch', t => {
  for (const missing of [false,true]) {
    const f = pairFixture(t,{tasks:['winner','tie']});
    const root = path.join(f.dir,f.manifest.pairs[0].parent);
    const result = JSON.parse(readFileSync(path.join(root,'result.json'),'utf8'));
    result.verifier_result.rewards.reward = 0;
    write(root,'result.json',result);
    write(root,'verifier/reward.txt',0);
    if (missing) {
      const file = path.join(f.dir,f.manifest.pairs[0].candidate,'agent/live/kz','session.jsonl');
      const events = readFileSync(file,'utf8').trim().split('\n').map(s => JSON.parse(s));
      write(path.dirname(file),path.basename(file),events.filter(e => e.event !== 'semantic_route_observation'));
    }
    assert.equal(f.run().reason,missing ? 'no_improvement' : 'official_score_improved');
  }
});
