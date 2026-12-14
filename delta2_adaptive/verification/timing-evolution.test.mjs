import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempSync,mkdirSync,rmSync,writeFileSync,readFileSync,cpSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {randomUUID,createHash} from 'node:crypto';
import {initialize,fit,diagnose,evaluate} from '../evolution/timing-study.mjs';
import {isDatedSnapshot,physicalUsage} from '../evolution/timing-receipts.mjs';
import {evaluateNoMonitor} from '../evolution/evaluate-no-monitor.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {seedWorkflow} from '../src/workflow.mjs';

const model='gpt-6.2-sol', endpoint='https://api-cn.relaycore.cn/v1/responses';
const roster={development:['dev-a','dev-b'],heldout:['holdout-a']};
const parse=file=>JSON.parse(readFileSync(file,'utf8'));
function put(file,obj) {
  mkdirSync(path.dirname(file),{recursive:true});
  writeFileSync(file,file.endsWith('.jsonl')?obj.map(r=>JSON.stringify(r)).join('\n')+'\n':JSON.stringify(obj));
}
function ledger(tokens) {
  const lease=randomUUID();
  return [{event:'request',lease,time:1,logical_request:1,role:'solver',requested_model:model,endpoint},
    {event:'llm_identity',lease,returned_model:null,returned_model_status:'not_disclosed'},
    {event:'settlement_attempt',lease,tokens,usage_known:true},
    {event:'settlement_accepted',lease,tokens,usage:{input_tokens:tokens-5,cache_read_input_tokens:2,cache_creation_input_tokens:1,output_tokens:2}}];
}
const wire = lease => ['request','request_shape'].map(event=>({event,lease,model}));
function create(t) {
  const dir=mkdtempSync(path.join(tmpdir(),'review-timing-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  return {dir,s:initialize(dir,roster)};
}
function trials(dir,s,selection,controls) {
  const split=selection?'heldout':'development', names=s[split], table={};
  const arms=controls ?? (selection?{native:null,fixed:s.policies.fixed,adaptive:s.policies[selection.selected]}:s.policies);
  for (const taskId of names) {
    table[taskId]={};
    for (const [arm,policy] of Object.entries(arms)) {
      const start=new Date().toISOString();
      const attempt=randomUUID(), job=taskId+'-'+arm,name=taskId+'__'+arm, campaign=path.join(dir,'campaign-'+job);
      const root=path.join(campaign,'jobs',job,name), live=path.join(root,'agent/live');
      const score=arm==='late'||arm==='adaptive'?1:0;
      put(path.join(root,'result.json'),{id:randomUUID(),task_checksum:'checksum-'+taskId,task_name:taskId,trial_name:name,
        exception_info:null,started_at:start,finished_at:start,verifier_result:{rewards:{reward:score}}});
      put(path.join(root,'verifier/reward.txt'),score);
      put(path.join(campaign,'admissions.json'),{rows:[{task:taskId,job,state:'done',engineering_clean:true,attempt_id:attempt,
        result:{engineering_clean:true,reward:score}}]});
      put(path.join(root,'lifecycle.json'),{attempt_id:attempt,stage:'cleanup_succeeded',failures:[]});
      put(path.join(live,'agent-exit.json'),{attempt_id:attempt,exit_code:0,signal:null,timed_out:false,stopped_by:null});
      put(path.join(campaign,'protocol.json'),{cross_task_memory:false,benchmark:'TB2',commit:'commit',model,endpoint,thinking:true,temperature:null,reasoning_effort:'low'});
      put(path.join(campaign,'budget-profile.json'),{model,endpoint,requests_per_task:400,tools_per_task:600,solver_seconds:7200,
        task_limit_microcny:50000000,input_ceiling_tokens:128000,max_output_tokens:16384,provider_billed_output_reservation_tokens:16384});
      put(path.join(live,'algorithm-identity.json'),{request_limit:400,tool_limit:600,solver_seconds:7200,per_task_cny:50,cli_critic:true,compact_roles:true});
      put(path.join(root,'agent/image-check.json'),{signature:{images:{main:['same']},uid:'0',gid:'0',cwd:'/app'}});
      const pin={policy,policyId:reviewPolicyId(policy),taskId,validationId:selection?.selectionId??s.studyId,
        sourceHash:s.sourceHash,workflowId:seedWorkflow().id,baseConfigId:'config'};
      const session='one';
      put(path.join(live,'kz/one.json'),{session,reviewTimingPin:pin});
      put(path.join(live,'kz/one.jsonl'),[{event:'delta_review_policy_loaded',session,...pin},
        {event:'delta_review_timing',session,policyId:pin.policyId,routeId:'D1',action:score?'continue':'review',fixedAction:'review',nativeAction:'review',legacyAction:'review'},
        {event:'outcome',session,callId:'tool-1',evidence:{id:'E1',callId:'tool-1',complete:true,executed:true}},
        {event:'semantic_route_action',session,route_id:'D1',callId:'tool-1'},
        {event:'semantic_route_observation',session,route_id:'D1',callId:'tool-1',evidence_id:'E1',complete:true}]);
      const requests=ledger(score?100:30);
      if (arm==='adaptive') {
        requests[1].returned_model=model+'-2026-12-12';
        requests[1].returned_model_status='disclosed';
      }
      put(path.join(live,'provider-events.jsonl'),requests);
      put(path.join(live,'route.jsonl'),wire(requests[0].lease));
      table[taskId][arm]=root;
    }
  }
  const index=path.join(dir,split+'.json');put(index,table);return index;
}
test('an exposed two-arm pilot measures the registered pair without selecting a threshold',t=>{
  const {dir,s}=create(t);
  const index=trials(dir,s,null,{native:null,fixed:s.policies.fixed});
  const pilot=diagnose(dir,index);
  assert.equal(pilot.summary.native.tasks,2);
  assert.equal(pilot.summary.fixed.tasks,2);
  assert.equal(pilot.summary.fixed.tokens,pilot.summary.native.tokens);
  assert.equal(pilot.fixedVsNative.commonPass.tasks,0);
  assert.equal(pilot.selected,undefined);
  assert.throws(()=>fit(dir,index),/missing or extra arm/);
});
test('paired real-host layout ranks official passes before tokens and locks an executable program', t=>{
  const {dir,s}=create(t);const index=trials(dir,s);
  const selected=fit(dir,index);
  assert.equal(selected.selected,'late');
  assert.deepEqual(parse(path.join(dir,'adaptive.json')),s.policies.late);
  assert.equal(fit(dir,index).selectionId,selected.selectionId);
  const heldout=trials(dir,s,selected), result=evaluate(dir,heldout);
  assert.equal(result.promoted,true);assert.deepEqual(result.adaptiveVsFixed.win,['holdout-a']);
  assert.equal(result.summary.fixed.tokens,30);assert.equal(result.summary.adaptive.tokens,100);
  assert.equal(result.rows[0].observed['[null,null,null,null]'],1);
  assert.equal(result.summary.fixed.modelIdentities[0].specificVersionDisclosed,false);
  assert.equal(result.summary.adaptive.modelIdentities[0].returnedModel,model+'-2026-12-12');
  assert.equal(result.summary.adaptive.modelIdentities[0].specificVersionDisclosed,true);
  assert.deepEqual(result.summary.adaptive.routeConditionChanges,[{task:'holdout-a',actions:1}]);
});
test('duplicate trial, registration mismatch, wrong timing binding and incomplete usage fail closed',t=>{
  const {dir,s}=create(t);const index=trials(dir,s);const trial=parse(index)['dev-a'].late;
  const file=path.join(trial,'agent/live/kz/one.json');const state=parse(file);
  put(file,{...state,reviewTimingPin:{...state.reviewTimingPin,validationId:'wrong'}});
  assert.throws(()=>fit(dir,index),/wrong study/);put(file,state);
  const eventFile=path.join(trial,'agent/live/provider-events.jsonl');
  const matching=ledger(100);
  put(path.join(trial,'agent/live/route.jsonl'),wire(matching[0].lease));
  put(eventFile,matching.slice(0,2));assert.throws(()=>fit(dir,index),/incomplete usage/);
  put(eventFile,ledger(100));const changed=parse(index);changed['dev-a'].late=changed['dev-a'].fixed;put(index,changed);
  assert.throws(()=>fit(dir,index),/wrong study/);
});
test('a policy that never changes a decision cannot earn credit for random wins',t=>{
  const {dir,s}=create(t),index=trials(dir,s),table=parse(index);
  for (const id of s.development) {
    const f=path.join(table[id].late,'agent/live/kz/one.jsonl');
    const events=readFileSync(f,'utf8').trim().split('\n').map(l=>JSON.parse(l));
    events[1].fixedAction=events[1].action;put(f,events);
  }
  assert.equal(fit(dir,index).selected,'fixed');
});
test('study rejects overlapping tasks, changed roster and previously exposed holdouts',t=>{
  const {dir}=create(t);
  assert.throws(()=>initialize(dir,{...roster,heldout:['dev-a']}),/overlaps/);
  assert.throws(()=>initialize(dir,{...roster,previouslyExposed:['holdout-a']}),/overlaps/);
  assert.throws(()=>initialize(dir,{...roster,heldout:['holdout-b']}),/conflicting/);
  assert.throws(()=>initialize(dir,{...roster,heldout:['install-windows-3.11']}),/overlaps/);
  assert.ok(initialize(path.join(dir,'dev-with-exposure'),{...roster,development:['install-windows-3.11','dev-a']}).studyId);
});
test('physical request receipt requires matching model identity, one full usage per lease',()=>{
  const events=ledger(53);
  const route=wire(events[0].lease);
  assert.equal(physicalUsage(events,model,endpoint,route).tokens,53);
  assert.throws(()=>physicalUsage([...events,events[3]],model,endpoint,route),/usage/);
  assert.throws(()=>physicalUsage([events[0],{...events[1],returned_model:'wrong'},...events.slice(2)],model,endpoint,route),/model/);
  assert.throws(()=>physicalUsage(events,model,endpoint,[...route,...wire('missing-physical-post')]),/incomplete usage/);
});

test('a same-alias dated snapshot is distinguishable from an unrelated model or malformed date',()=>{
  const rows=ledger(12), route=wire(rows[0].lease);
  for(const alias of [model+'-2026-12-12',model+'-20261212',model+'-20240229']){
    assert.equal(isDatedSnapshot(model,alias),true);
    rows[1].returned_model=alias;
    const {observed}=physicalUsage(rows,model,endpoint,route);
    assert.equal(observed[JSON.stringify([alias,null,null,null])],1);
  }
  for(const wrong of ['gpt-6.1-sol-2026-12-12',model+'-preview-2026-12-12',model+'-20260229',model+'-2026-1212',model+'-2026-01-01-2']){
    rows[1].returned_model=wrong;
    assert.throws(()=>physicalUsage(rows,model,endpoint,route),/returned model/);
  }
});

test('soft review attribution requires its completed planner response; dispatched but unexecuted tools cannot earn credit',t=>{
  const {dir,s}=create(t),index=trials(dir,s),table=parse(index);
  for (const id of s.development) {
    const f=path.join(table[id].late,'agent/live/kz/one.jsonl');
    const events=readFileSync(f,'utf8').trim().split('\n').map(l=>JSON.parse(l));
    if(id==='dev-a') events.find(r=>r.event==='outcome').evidence.executed=false;
    else {
      const d=events.find(r=>r.event==='delta_review_timing');
      Object.assign(d,{action:'review',fixedAction:'continue'});
      events.push({event:'semantic_planner_started',session:'one',trigger:{kind:'route_window'}},
        {event:'request_completed',session:'one',role:'semantic_planner',completed:false});
    }
    put(f,events);
  }
  assert.equal(fit(dir,index).selected,'fixed');
});

test('whole-task Monitor-off heldout evaluator verifies both real receipt chains and exercised planner review',t=>{
  const {dir,s}=create(t), task=s.heldout[0],campaign=path.join(dir,'heldout');
  const sha=b=>createHash('sha256').update(b).digest('hex');
  const saved=(name,value)=>put(path.join(campaign,name),value);
  const policies={fixed:{version:2,stallThreshold:3},evolved:{version:3,stallThreshold:3,blockedReviewAfter:4}};
  const selection={studyId:s.studyId,decision:'promote',sourceHash:s.sourceHash,developmentTasks:s.development,
    heldout:s.heldout,selectedPolicy:policies.evolved};
  selection.selectionId=sha(JSON.stringify(selection)); saved('selection.json',selection);
  const spec={tasks:s.heldout,sourceHash:s.sourceHash,excluded:s.development,createdAt:s.created,
    developmentStudy:s.studyId,selectionSha256:sha(JSON.stringify(selection))};
  spec.studyId=sha(JSON.stringify(spec));saved('paired-study.json',spec);
  const plan={mode:'evolved-no-monitor',tasks:s.heldout,sourceHash:s.sourceHash,validation:spec.studyId,policies};
  saved('timing-plan.json',plan);
  const index=trials(dir,s,{selectionId:spec.studyId},policies),jobs=[];
  for(const [arm,origin] of Object.entries(parse(index)[task])) {
    const job=path.basename(path.dirname(origin)),source=path.resolve(origin,'../../..');
    const result=path.join(campaign,'jobs',job,path.basename(origin));
    cpSync(origin,result,{recursive:true});
    jobs.push({...parse(path.join(source,'admissions.json')).rows[0],arm});
    saved('protocol.json',{...parse(path.join(source,'protocol.json')),timing:plan,monitorEnabled:false});
    cpSync(path.join(source,'budget-profile.json'),path.join(campaign,'budget-profile.json'));
    put(path.join(result,'agent/live/monitor-ablation.json'),{task,validation:spec.studyId,arm:'monitor-off',trialArm:arm,
      monitorEnabled:false,plannerEnabled:true,criticEnabled:true,policy:policies[arm]});
    if(arm==='evolved') {
      const file=path.join(result,'agent/live/kz/one.jsonl');
      const entries=readFileSync(file,'utf8').trim().split('\n').map(l=>JSON.parse(l));
      Object.assign(entries[1],{action:'review',fixedAction:'continue',reason:'blocked_operation'});
      entries.splice(2,0,{session:'one',event:'semantic_planner_started',trigger:{kind:'route_window'}},
        {session:'one',event:'request_completed',role:'semantic_planner',completed:true});
      put(file,entries);
    }
  }
  saved('admissions.json',{rows:jobs});saved('claimed-pending.json',{rows:jobs});
  saved('ready.json',{files:Object.fromEntries(['timing-plan.json','paired-study.json','selection.json','claimed-pending.json','protocol.json']
    .map(f=>[f,sha(readFileSync(path.join(campaign,f)))]))});
  const report=evaluateNoMonitor(campaign);
  assert.deepEqual(report.exercised,[task]);assert.equal(report.summary.evolved.tokens,30);
  assert.equal(report.summary.fixed.modelIDUndisclosedRequests,1);
  assert.equal(report.pairs[0].evolved.firstExecutedFixedDivergence.confirmation,'planner_response_completed');
  const p=path.join(campaign,'jobs',jobs[1].job,task+'__evolved','agent/live/monitor-ablation.json');
  put(p,{...parse(p),monitorEnabled:true});assert.throws(()=>evaluateNoMonitor(campaign),/effective arm/);
});
