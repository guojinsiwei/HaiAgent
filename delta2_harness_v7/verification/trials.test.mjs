import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposableSync,mkdirSync,writeFileSync,readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {seedPolicy,featuresFor,parsePolicy} from '../src/evolved-policy.mjs';
import {configuration} from '../src/policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {applyEvolution} from '../src/harness-step.mjs';
import {historyPage} from '../src/history-review.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {pairedTrials,trialDecisions} from '../evolution/trials.mjs';
import {start,status,advance,evaluate} from '../evolution/cycle.mjs';

const hash=data=>createHash('sha256').update(data).digest('hex');
const seed=seedPolicy();
const history=featuresFor({history:{repeats:4,pages:[{id:'E1'}]},alternatives:1});
const policy=action=>parsePolicy({...seed,rules:[{action,when:[
  {feature:'history',op:'gte',value:1},{feature:'repeats',op:'gte',value:4}]}]});
const challenger=policy('review');
function choice(p) {
  const planner=new SemanticPlanner(configuration({semanticPlannerEnabled:true,monitorEnabled:false,reviewTimingPolicy:p}));
  planner.state.routes.push({id:'D1',executions:0},{id:'D2',status:'ready'});
  planner.select('D1',3,{});
  const scope='sha256:'+'a'.repeat(64);
  for(let i=1;i<=5;i++)
    planner.observeHistory(historyPage('E1',0,'same page','call'+i,scope,{tools:i,requests:i}));
  applyEvolution(planner,{clock:3,scope,tools:5});
  return planner.drain().find(e=>e.event==='harness_decision');
}
function review(p=challenger,switched=false) {
  const d=choice(p);
  const trigger={kind:'route_window',evolution:{decisionId:d.decisionId,action:d.action}};
  trigger.history={pages:[{id:'E1',offset:0}]};
  if(d.action==='revisit')trigger.revisitId='D2';
  const aux={role:'semantic_planner',usage:{requests:4}};
  return [d,{event:'semantic_planner_started',trigger},{event:'request_admitted',...aux},
    {event:'request_completed',...aux,completed:true},
    {event:switched?'semantic_route_switched':'semantic_route_selected',source:'planner',trigger,
      evaluations:[{route_id:'D1'},{route_id:'D2'}],
      revision:2,from:'D1',to:switched?'D2':'D1'}];
}
test('only admitted, completed and accepted route plans count, including a confirmed stay',()=>{
  for (const action of ['review','compare','revisit']) {
    const p=policy(action), journal=review(p,action==='revisit');
    assert.deepEqual(trialDecisions(journal,seed,p),[{features:history,action,baseline:'continue',ruleIndex:0}]);
    for (let i=0;i<journal.length;i++)
      assert.deepEqual(trialDecisions(journal.filter((_,j)=>j!==i),seed,p),[]);
    for (const change of [{completed:false},{usage:{requests:7}}]) {
      const altered=structuredClone(journal);
      Object.assign(altered[3],change);
      assert.deepEqual(trialDecisions(altered,seed,p),[]);
    }
    for (const change of [{source:'fallback'},{trigger:{}},{from:'D2'},{revision:4}]) {
      const altered=structuredClone(journal);
      Object.assign(altered.at(-1),change);
      assert.deepEqual(trialDecisions(altered,seed,p),[]);
    }
    const cancelled=journal.toSpliced(4,0,{event:'semantic_plan_cancelled'});
    assert.deepEqual(trialDecisions(cancelled,seed,p),[]);
  }
  const journal=review(policy('compare'));
  assert.equal(trialDecisions(journal,challenger,policy('compare'))[0].baseline,'review');
  assert.deepEqual(trialDecisions(journal,policy('compare'),policy('compare')),[]);
  assert.throws(()=>trialDecisions([choice(challenger),choice(challenger)],seed,challenger),/duplicate/);
  assert.throws(()=>trialDecisions([{...choice(challenger),ruleIndex:3}],seed,challenger),/policy/);
});
test('removing an unnecessary review requires a completed dispatch on the same route',()=>{
  const evidence={id:'E1',callId:'native',complete:true,executed:true};
  const rows=[choice(seed),{event:'outcome',callId:'native',evidence},
    {event:'semantic_route_action',callId:'native',route_id:'D1'},
    {event:'semantic_route_observation',callId:'native',evidence_id:'E1',complete:true,route_id:'D1'}];
  const verify=rows=>trialDecisions(rows,challenger,seed);
  assert.deepEqual(verify(rows),[{features:history,action:'continue',baseline:'review',ruleIndex:-1}]);
  for (let i=0;i<rows.length;i++) assert.deepEqual(verify(rows.filter((_,j)=>j!==i)),[]);
  assert.deepEqual(verify(rows.toSpliced(1,0,{event:'semantic_planner_started'})),[]);
  assert.deepEqual(verify(rows.with(3,{...rows[3],route_id:'D2'})),[]);
  assert.deepEqual(verify(rows.with(1,{...rows[1],evidence:{...evidence,executed:false}})),[]);
  assert.deepEqual(verify(rows.toSpliced(2,0,{...choice(seed),decisionId:'8'.repeat(64)})).length,0);
});

function nativeStep() {
  const evidence={id:'E2',callId:'native2',complete:true,executed:true};
  return [{event:'outcome',callId:'native2',evidence},
    {event:'semantic_route_action',callId:'native2',route_id:'D1'},
    {event:'semantic_route_observation',callId:'native2',evidence_id:'E2',complete:true,route_id:'D1'}];
}
test('a plan cannot earn credit until a matching completed dispatch, with no same-page replay',()=>{
  const plan=review(), step=nativeStep(), repeat={event:'history_read',page:{id:'E1',offset:0}};
  for(const [tail,expected] of [[[],0],[step,1],[[repeat,...step],0],
    [[{...repeat,page:{id:'E1',offset:8000}},...step],1],
    [[...step.slice(0,2),{...step[2],route_id:'D2'}],0],
    [[{event:'semantic_planner_started'},...step],0]]) {
    const outcomes=[];
    assert.equal(trialDecisions([...plan,...tail],seed,challenger,outcomes).length,expected);
    assert.equal(outcomes.length,1);
    assert.equal(outcomes[0].repeated,Number(tail[0]===repeat));
  }
});

function put(file,value) {
  mkdirSync(path.dirname(file),{recursive:true});
  writeFileSync(file,file.endsWith('.jsonl')?value.map(v=>JSON.stringify(v)).join('\n')+'\n':JSON.stringify(value));
}
const read=file=>JSON.parse(readFileSync(file,'utf8'));
function campaign(root,candidate=challenger,options={}) {
  const tasks=options.study?.tasks??['test-task'],sourceHash=workflowSourceIdentity().sourceHash;
  const now=new Date().toISOString();
  const {studyId:registered,...reg}=options.study??{tasks,sourceHash,createdAt:now};
  const studyId=hash(JSON.stringify(reg));
  if(registered)assert.equal(studyId,registered);
  const policies=options.study?.policies??{incumbent:seed,challenger:candidate};
  const plan={tasks,sourceHash,validation:studyId,policies};
  const model='gpt-6.2-sol',endpoint='https://api-cn.relaycore.cn/v1/responses';
  const rows=tasks.flatMap(task=>Object.keys(policies).map(arm=>({job:'job-'+arm+
    (tasks.length===1?'':'-'+task),stage:'first',arm,task,state:'pending'})));
  const files={
    'paired-study.json':{...reg,studyId},'timing-plan.json':plan,'claimed-pending.json':{rows},
    'protocol.json':{timing:plan,monitorEnabled:false,model,endpoint,cross_task_memory:false,benchmark:'TB2',
      commit:'frozen',temperature:null,thinking:true,reasoning_effort:'low'},
    'budget-profile.json':{model,endpoint,requests_per_task:400,tools_per_task:600,solver_seconds:7200,
      task_limit_microcny:50000000,input_ceiling_tokens:128000,max_output_tokens:16384,
      provider_billed_output_reservation_tokens:16384,jobs:rows.map(r=>r.job)}
  };
  const seal={passed:true,files:{}};
  for (const [name,value] of Object.entries(files)) {
    put(path.join(root,name),value);
    seal.files[name]=hash(JSON.stringify(value));
  }
  put(path.join(root,'ready.json'),seal);
  const jobs=[];
  for (const row of rows) {
    const {arm,job,task}=row,isChild=arm==='challenger',policy=policies[arm],session=randomUUID(),attempt=randomUUID();
    const reward=options.lose && isChild?0:1;
    const trial=path.join(root,'jobs',job,'native'),live=path.join(trial,'agent/live');
    jobs.push({...row,state:'done',engineering_clean:true,attempt_id:attempt,result:{reward,engineering_clean:true}});
    put(path.join(trial,'result.json'),{id:randomUUID(),task_checksum:'same',task_name:task,trial_name:'native',
      exception_info:null,started_at:now,finished_at:now,verifier_result:{rewards:{reward}}});
    put(path.join(trial,'verifier/reward.txt'),reward);
    put(path.join(trial,'lifecycle.json'),{attempt_id:attempt,stage:'cleanup_succeeded',failures:[]});
    put(path.join(trial,'agent/image-check.json'),{signature:{images:{main:['same']}}});
    put(path.join(live,'agent-exit.json'),{attempt_id:attempt,exit_code:0,signal:null,timed_out:false,stopped_by:null});
    put(path.join(live,'algorithm-identity.json'),{request_limit:400,tool_limit:600,solver_seconds:7200,per_task_cny:50,
      cli_critic:true,compact_roles:true});
    put(path.join(live,'monitor-ablation.json'),{task,validation:studyId,arm:'monitor-off',trialArm:arm,
      monitorEnabled:false,plannerEnabled:true,criticEnabled:true,plannerProtocol:3,policyId:reviewPolicyId(policy),policy});
    const pin={policy,policyId:reviewPolicyId(policy),taskId:task,validationId:studyId,sourceHash,
      workflowId:seedWorkflow().id,baseConfigId:'shared'};
    put(path.join(live,'kz/log.json'),{session,reviewTimingPin:pin});
    put(path.join(live,'kz/log.jsonl'),[{event:'delta_review_policy_loaded',...pin},
      ...(options.trace?options.trace(policy,isChild):isChild?review(candidate):[choice(seed)]),...(isChild?nativeStep():[])].map(e=>({...e,session})));
    const physical=[],wire=[];
    for(const role of (isChild?['solver','semantic_planner']:['solver'])) {
      const lease=randomUUID();
      physical.push({event:'request',logical_request:role==='solver'?1:4,time:now,role,lease,requested_model:model,endpoint},
        {event:'llm_identity',lease,returned_model:model},
        {event:'settlement_attempt',lease,tokens:10,usage_known:true},
        {event:'settlement_accepted',lease,tokens:10,usage:{input_tokens:3,cache_read_input_tokens:3,cache_creation_input_tokens:1,output_tokens:3}});
      wire.push({event:'request',lease,model},{event:'request_shape',lease,model});
      if(options.study && !isChild) {
        physical.at(-2).tokens=physical.at(-1).tokens=40;
        physical.at(-1).usage.input_tokens+=30;
      }
    }
    put(path.join(live,'provider-events.jsonl'),physical);
    put(path.join(live,'route.jsonl'),wire);
  }
  put(path.join(root,'admissions.json'),{rows:jobs});
  return path.join(root,'jobs/job-challenger/native');
}

test('whole-task admission checks official scores, physical usage and treatment provenance',()=>{
  using temp=mkdtempDisposableSync(path.join(tmpdir(),'v7-proof-'));
  const root=temp.path,trial=campaign(root),live=path.join(trial,'agent/live');
  const load=()=>pairedTrials(root,seed,challenger);
  const [pair]=load();
  assert.deepEqual([pair.task,pair.before.tokens,pair.after.tokens,pair.interventions.length],['test-task',10,20,1]);
  assert.equal(pair.after.roles.semantic_planner.requests,1);
  assert.deepEqual(pair.incumbentOpportunities,[{action:'continue',features:history,revision:1,routeId:'D1',clock:3}]);
  assert.equal(pair.challengerOpportunities[0].action,'review');
  assert.throws(()=>pairedTrials(root,challenger,seed),/study/);
  for(const [file,corrupt] of [
    [path.join(live,'monitor-ablation.json'),r=>r.monitorEnabled=true],
    [path.join(live,'monitor-ablation.json'),r=>r.plannerProtocol=2],
    [path.join(trial,'agent/image-check.json'),r=>r.signature.images.main=['different']],
    [path.join(root,'admissions.json'),r=>r.rows[1].result.engineering_clean=false],
    [path.join(root,'admissions.json'),r=>r.rows[1].arm='incumbent'],
    [path.join(root,'budget-profile.json'),r=>r.requests_per_task=500],
    [path.join(live,'kz/log.json'),r=>r.reviewTimingPin.validationId='other'],
    [path.join(live,'agent-exit.json'),r=>r.attempt_id='other'],
    [path.join(trial,'verifier/reward.txt'),()=>0],
  ]) {
    const prior=read(file),value=structuredClone(prior);
    corrupt(value);
    put(file,typeof value==='number'?0:value);
    assert.throws(load);
    put(file,prior);
  }
  const events=path.join(live,'provider-events.jsonl');
  const data=readFileSync(events,'utf8').trim().split('\n').map(s=>JSON.parse(s));
  put(events,data.slice(0,4));
  assert.throws(load,/Planner|usage/);
  put(events,data.slice(0,-1));
  assert.throws(load,/usage/);
  put(events,data);
  const journal=path.join(live,'kz/log.jsonl');
  const valid=readFileSync(journal,'utf8').trim().split('\n').map(s=>JSON.parse(s));
  put(journal,valid.map(e=>e.event==='harness_decision'?{...e,tools:e.tools+1}:e));
  assert.throws(load,/decision evidence/);
  put(journal,valid);
  mkdirSync(path.join(trial,'../other'));
  assert.throws(load,/fresh/);
});

test('a paid comparison needs a current evaluation for both the original and a new route',()=>{
  using temp=mkdtempDisposableSync(path.join(tmpdir(),'v7-compare-'));
  const p=policy('compare'),trial=campaign(temp.path,p);
  const load=()=>pairedTrials(temp.path,seed,p);
  const journal=path.join(trial,'agent/live/kz/log.jsonl');
  const rows=readFileSync(journal,'utf8').trim().split('\n').map(s=>JSON.parse(s));
  const current=rows.find(r=>r.event==='semantic_route_selected');
  current.proposed_ids=['D2'];
  current.evaluations=[{route_id:'D1',assessment_source:'carried_history'},{route_id:'D2',assessment_source:'current_model'}];
  put(journal,rows);
  assert.throws(load,/evaluation/);
  current.evaluations[0].assessment_source='current_model';
  put(journal,rows);
  assert.equal(load()[0].interventions[0].action,'compare');
});

// Synthetic host fixtures exercise the actual controller across disk reloads.
// The new native context is disjoint from the history-only bootstrap.
function reads(policy) {
  const pl=new SemanticPlanner(configuration({semanticPlannerEnabled:true,monitorEnabled:false,reviewTimingPolicy:policy}));
  pl.state.routes.push({id:'D1',executions:0,evidence_ids_observed:[],complete_observations:0});
  pl.select('D1',0,{});
  const scope='sha256:'+'c'.repeat(64), evidence={};
  for(let n=1;n<=5;n++){
    const id='E'+n;
    pl.active().executions++;
    pl.state.timing.receipts.push(id);
    evidence[id]={id,tool:'read',key:'k'+(n%2),stdout:'file '+(n%2),executionStatus:'native_tool_returned',
      complete:true,executed:true,category:'read',before:scope,after:scope};
    pl.evaluateReviewTiming(pl.active(),evidence,n);
    applyEvolution(pl,{clock:n,scope,tools:n});
    if(pl.state.pending)break;
  }
  return pl.drain().filter(e=>e.event==='harness_decision');
}
test('two persisted rounds: isolated bootstrap, pair-backed promotion, new exploration rule and rollback on loss',()=>{
  using temp=mkdtempDisposableSync(path.join(tmpdir(),'v7-rounds-'));
  const root=path.join(temp.path,'lineage');
  const plan={batches:[['alpha','beta'],['gamma','theta']],holdout:['final']};
  assert.throws(()=>start(root,{...plan,holdout:['alpha']}),/disjoint/);
  assert.throws(()=>start(root,{...plan,holdout:['path-tracing']}),/disjoint/);
  const first=start(root,plan);
  assert.throws(()=>evaluate(root,temp.path),/No frozen/);
  assert.equal(first.state.generation,0);
  assert.deepEqual(first.state.incumbent,seed);
  assert.equal(first.state.challenger.rules[0].action,'contrast');
  const c1=path.join(temp.path,'paired-1');
  campaign(c1,null,{study:first.study,trace:(policy,child)=>child?review(policy):[...reads(policy),choice(policy)]});
  const second=advance(root,c1);
  assert.ok(second.state.audit.promote);
  assert.equal(second.state.generation,1);
  assert.deepEqual(second.state.incumbent,first.state.challenger);
  assert.ok(second.state.challenger.rules.some(r=>r.action==='compare'));
  assert.ok(second.state.challenger.rules.find(r=>r.action==='compare').when.some(c=>c.feature==='reinspections'));
  assert.ok(second.state.challenger.rules.some(r=>r.action==='contrast'));
  assert.throws(()=>advance(root,c1),/Wrong registered round/);
  const c2=path.join(temp.path,'paired-2');
  campaign(c2,null,{study:second.study,lose:true,trace:(policy,child)=>{
    const points=reads(policy);
    if(!child)return points;
    const d=points.at(-1);
    assert.equal(d.action,'compare');
    const trigger={kind:'route_window',evolution:{decisionId:d.decisionId,action:'compare'}};
    const suffix=review().slice(1);
    Object.assign(suffix[0],{trigger});
    Object.assign(suffix.at(-1),{trigger,proposed_ids:['D2'],evaluations:[{route_id:'D1'},{route_id:'D2'}]});
    return [...points,...suffix];
  }});
  const last=advance(root,c2);
  assert.equal(last.state.generation,1);
  assert.deepEqual(last.state.incumbent,second.state.incumbent);
  assert.equal(last.state.audit.exercised.losses,2);
  assert.ok(last.state.audit.reasons.includes('lost_pass'));
  assert.equal(last.study,null);
  assert.throws(()=>advance(root,c2),/No pending/);
  assert.equal(last.finalStudy.purpose,'evaluation');
  assert.deepEqual(last.finalStudy.tasks,plan.holdout);
  assert.throws(()=>evaluate(root,c2),/Wrong evaluation/);
  const c3=path.join(temp.path,'heldout');
  campaign(c3,null,{study:last.finalStudy,trace:(policy,child)=>child?review(policy):[choice(policy)]});
  const report=evaluate(root,c3);
  assert.equal(report.common,1);
  assert.equal(report.seed.commonTokens,40);
  assert.equal(report.evolved.commonTokens,20);
  assert.equal(report.evolved.identities[0].versionStatus,'具体版本未披露');
  assert.throws(()=>advance(root,c3),/No pending/);
  assert.deepEqual(status(root),last);
  put(path.join(first.dir,'incumbent.json'),challenger);
  assert.throws(()=>status(root));
});
