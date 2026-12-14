import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash, randomUUID} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {assessCandidate} from '../evolution/gate.mjs';
import {createPolicy} from '../src/route-evolution.mjs';

const policy = createPolicy({excludedTaskIds:['train-a'],rules:[{trigger:'monitor_stalled',axis:'target'}]});
const hashFile = name => createHash('sha256').update(readFileSync(new URL('../src/'+name,import.meta.url))).digest('hex');
const modules = Object.fromEntries(['plugin.mjs','full-integration.mjs','full-task.mjs'].map(n => [n,hashFile(n)]));
function write(root,name,data) {
  const file = path.join(root,name);
  mkdirSync(path.dirname(file),{recursive:true});
  writeFileSync(file, name.endsWith('.jsonl') ? data.map(row => JSON.stringify(row)).join('\n')+'\n' : JSON.stringify(data));
}
function fixture(t, options={}) {
  const base = mkdtempSync(path.join(tmpdir(),'delta-gate-'));
  t.after(() => rmSync(base,{recursive:true,force:true}));
  const id = 'heldout-b', rows = [];
  for (const arm of ['parent','candidate']) {
    const newer = arm === 'candidate', model = options.gpt ? 'gpt-6.1-sol':'deepseek-flash';
    const campaign = path.join(base,arm), root = path.join(campaign,'jobs',arm,id+'__'+arm);
    rows.push(root);
    const live = path.join(root,'agent/live'), trialName = path.basename(root);
    const attempt_id = randomUUID(), lease = randomUUID(), session = randomUUID(), endpoint = 'https://relay.example.test';
    const budget = {model,endpoint,requests_per_task:400,tools_per_task:600,solver_seconds:7200,task_limit_microcny:50000000,
      input_ceiling_tokens:128000,max_output_tokens:16384,provider_billed_output_reservation_tokens:65536};
    if (newer && options.missingCap) delete budget.max_output_tokens;
    write(campaign,'budget-profile.json',budget);
    write(campaign,'protocol.json',{benchmark:'TB2',commit:'version',model,endpoint,temperature:0,thinking:false});
    write(root,'result.json',{trial_name:trialName,task_name:id,task_checksum:options.noChecksum ? null:'version-sha',exception_info:null,finished_at:'2026-12-08T11:00:00Z',
      verifier_result:{rewards:{reward:newer ? options.score ?? 1:1}}});
    write(root,'verifier/reward.txt',newer ? options.score ?? 1 : 1);
    write(root,'lifecycle.json',{attempt_id,stage:'cleanup_succeeded',failures:[]});
    write(root,'agent/image-check.json',{signature:{images:{main:['pinned-image']},uid:'1000',gid:'1000',cwd:'/app'}});
    write(live,'algorithm-identity.json',{request_limit:400,tool_limit:600,solver_seconds:7200,per_task_cny:50});
    write(live,'loaded-candidate.json',{loaded:modules});
    write(live,'agent-exit.json',{attempt_id,exit_code:0});
    const tokens = newer ? 80:100;
    if (options.gpt) {
      write(live,'route.jsonl',[{event:'request',lease,model}]);
      write(live,'gpt-settlement.jsonl',[{lease,model,status:'completed',provider_usage:{input_tokens:tokens-1,output_tokens:1,total_tokens:tokens}}]);
    } else {
      write(live,'route.jsonl',[{event:'request_shape',model}]);
      const events = [{event:'request',lease},{event:'settlement_attempt',lease,tokens,usage_known:true},{event:'settlement_accepted',lease}];
      if (newer && options.unknown) events.push({event:'request',lease:randomUUID()});
      write(live,'provider-events.jsonl',events);
    }
    const pin = newer ? {policy_id:policy.id,task_id:id}:null;
    write(live,'kz/session.json',{configId:'identical',session,full:{routeEvolutionPin:pin}});
    const events = [{event:'created'}];
    if (newer) events.push({event:'route_evolution_context',status:'enabled',policy_id:policy.id,
      evolution_module_sha256:options.wrongSource ? 'wrong':hashFile('route-evolution.mjs')},
      {event:'route_evolution_decision',policy_id:policy.id,hint_id:policy.id.slice(0,12)+'/monitor_stalled',
        trigger:'monitor_stalled',route_id:'D3',preferred_axis:'target',selected_axis:'target'},
      {event:'semantic_route_action',route_id:'D3',callId:'c1'},
      {event:'semantic_route_observation',route_id:'D3',evidence_id:'E2',complete:!options.incomplete},
      {event:'outcome',callId:options.wrongCall?'another':'c1',nativeError:false,
        evidence:{id:'E2',callId:'c1',semanticRoute:'D3',complete:true,executed:true}});
    write(live,'kz/session.jsonl',events.map(e => ({...e,session})));
  }
  const manifest = {schema:1,split:'validation',pairs:[{taskId:id,parent:rows[0],candidate:rows[1]}]};
  return {run:() => assessCandidate(policy,manifest,base),rows,manifest};
}

test('both provider receipts support a measured tie-break on a paired held-out trial', t => {
  for (const gpt of [false,true]) {
    const r = fixture(t,{gpt}).run();
    assert.equal(r.reason,'same_scores_fewer_tokens');
    assert.equal(r.accepted,true);
    assert.deepEqual(r.tokens,[100,80]);
  }
});
test('reduced token use never compensates for a lost official score', t => {
  assert.equal(fixture(t,{score:0}).run().reason,'official_score_regressed');
});
test('an advised route without a completed observation fails the gate', t => {
  assert.equal(fixture(t,{incomplete:true}).run().reason,'changed_advice_not_executed');
  assert.equal(fixture(t,{wrongCall:true}).run().reason,'changed_advice_not_executed');
});
test('unknown physical requests, training overlap and reused policy fail closed', t => {
  assert.throws(fixture(t,{unknown:true}).run,/settlement/);
  const f = fixture(t);
  f.manifest.pairs[0].taskId='train-a';
  assert.throws(f.run,/heldout/);
  f.manifest.pairs[0].taskId='heldout-b';
  f.manifest.pairs[0].candidate=f.rows[0];
  assert.throws(f.run,/not loaded/);
});
test('configuration drift invalidates the pair', t => {
  const f = fixture(t);
  write(f.rows[1],'agent/image-check.json',{signature:{images:{main:['another-image']}}});
  assert.throws(f.run,/unmatched/);
  assert.throws(fixture(t,{missingCap:true}).run,/budget/);
  assert.throws(fixture(t,{wrongSource:true}).run,/source mismatch/);
  assert.throws(fixture(t,{noChecksum:true}).run,/mismatched official/);
});
test('the verifier receipt must agree with the Harbor result', t => {
  const f = fixture(t);
  write(f.rows[1],'verifier/reward.txt',0);
  assert.throws(f.run,/scores disagree/);
});
