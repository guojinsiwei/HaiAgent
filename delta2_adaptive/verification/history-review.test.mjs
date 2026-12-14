import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {FullTask} from '../src/full-task.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {historyPage} from '../src/history-review.mjs';
import {parseReviewPolicy, routeReviewPolicy} from '../src/review-timing.mjs';
import {configuration,Policy} from '../src/policy.mjs';
import {installFull} from '../src/full-integration.mjs';
import {timingExposure} from '../evolution/timing-receipts.mjs';

const scope='sha256:'+'a'.repeat(64);
const policy=n=>parseReviewPolicy({version:5,stallThreshold:3,historyRepeats:n});
const config=(p=policy(3))=>configuration({semanticPlannerEnabled:true,monitorEnabled:false,reviewTimingPolicy:p});
function active(p=policy(3)){
  const plan=new SemanticPlanner(config(p));
  plan.state.routes.push({id:'D1',executions:0,reviewed_at:0,evidence_ids_observed:[]});
  plan.select('D1',3,{});
  plan.state.lastAttemptClock=3;
  plan.drain();
  return plan;
}
function page(n,id='E1',offset=0,text='body'){
  return historyPage(id,offset,text,'c'+n,scope,{tools:n,requests:n});
}
function read(planner,p,clock=3){
  planner.observeHistory(p);
  planner.reviewHistory(clock,p.scope,p.tools);
  return planner.due(clock);
}

test('the extra opportunity is opt-in, requires independent turns and handles alternating receipts',()=>{
  assert.throws(()=>policy(2));
  assert.throws(()=>parseReviewPolicy({...policy(3),readRepeats:3}));
  for (const p of [null,routeReviewPolicy,{version:4,readRepeats:3,failedChecks:0,stallThreshold:3},policy(5)]) {
    const pl=active(p);
    for (let i=1;i<=5;i++) assert.equal(read(pl,page(i)),false);
    assert.equal(read(pl,page(6)),p?.version===5);
  }
  const plan=active();
  for (let i=1;i<=5;i++) assert.equal(read(plan,page(i,i%2?'E1':'E2')),i===5);
  assert.deepEqual(plan.state.pending.evidence_ids,['E1','E2']);
  assert.equal(plan.state.pending.kind,'route_window');
  assert.equal(plan.active().executions,0);
  const parallel=active();
  for (let i=1;i<=12;i++) assert.equal(read(parallel,{...page(i),request:1}),false);
});

test('fresh pages, changed contents, gaps, empty replies, work in flight and workspace changes break or defer repetition',()=>{
  for(const altered of [page(4,'E1',8000),page(4,'E1',0,'changed'),page(4,'E1',0,''),
      page(5),{...page(4),call:page(1).call},{...page(4),scope:'sha256:'+'b'.repeat(64)}]){
    const pl=active();
    for(let n=1;n<=3;n++)read(pl,page(n));
    assert.equal(read(pl,altered),false);
  }
  const pl=active();
  for(let i=1;i<=4;i++)pl.observeHistory(page(i));
  pl.reviewHistory(3,scope,5);
  pl.reviewHistory(3,'unknown',4);
  assert.equal(pl.state.pending,null);
  pl.state.bindings.job={route:'D1',revision:1};
  pl.reviewHistory(3,scope,4);
  assert.equal(pl.state.pending,null);
  pl.queue('failed_check_loop',['E2']);
  delete pl.state.bindings.job;
  pl.reviewHistory(3,scope,4);
  assert.equal(pl.state.pending.kind,'failed_check_loop');
  pl.select('D1',3,{});
  assert.equal(read(pl,page(5)),false);
});

test('checkpoint preserves streak; same-clock repeated reads cannot keep requesting reviews after failure or success',()=>{
  for(const fail of [true,false]){
    const pl=active();
    for(let n=1;n<=3;n++)read(pl,page(n));
    const restored=new SemanticPlanner(config(),JSON.parse(JSON.stringify(pl.state)));
    assert.ok(read(restored,page(4)));
    restored.started(3);
    if(fail) restored.unavailable('failed',3);
    else restored.select('D1',3,{source:'planner'});
    for(let n=5;n<=70;n++)assert.equal(read(restored,page(n)),false);
    assert.equal(restored.state.pending,null);
    assert.ok(restored.state.timing.pages.length<=12);
  }
});

test('interrupted history review cannot replay a paid request after restore or overshadow the regular window',()=>{
  const pl=active();
  for(let n=1;n<=4;n++)read(pl,page(n));
  assert.ok(pl.due(3));
  pl.started(3);
  const restored=new SemanticPlanner(config(),structuredClone(pl.state));
  assert.equal(restored.due(3),false);
  assert.equal(restored.state.pending,null);
  for(let n=5;n<=12;n++)assert.equal(read(restored,page(n)),false);
  assert.equal(restored.archiveView().lastHistoryReviewClock,undefined);
  assert.equal(restored.archiveView().timing.pages,undefined);
  assert.ok(restored.state.timing.pages.length);
  const atWindow=active();
  atWindow.active().executions=atWindow.config.semanticRouteWindow;
  for(let n=1;n<=6;n++)assert.equal(read(atWindow,page(n)),false);
});

for (const switchRoute of [false,true]) test('integration: a single review on a frozen clock can '+
  (switchRoute?'switch route':'keep the route')+' and passes the advice to the Solver',async t=>{
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'delta-history-review-'));
  const prior=process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL='3';
  t.after(()=>{if(prior===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=prior;});
  const full=new FullTask(config());
  const entry={id:'fixture',rawDir:dir.path,full,policy:new Policy(config())};
  full.state.taskGoal='Implement a parser.';
  full.state.route={provider:'offline',model:'fixture'};
  const events=[],requests=[],handlers={},tools={};
  function persist(e,event,detail){events.push(structuredClone({event,...detail}),...structuredClone(e.full.planner.drain()));}
  const evaluation={suitability:0.8,disposition:'retain',reason:'Check input',evidence_ids:[]};
  const ctx={
    on(name,fn){handlers[name]=fn;},
    tools:{register(tool){tools[tool.name]=tool;}},
    llm:{stream(options) {
      return handlers['llm/stream'](options,async function*() {
        const {system,messages}=options;
        requests.push({system,messages});
        const first=requests.length===1;
        const reply={task_model:{problem:'parse',environment:'CSV',unknowns:[]},
          reason:'check input',evidence_ids:[],existing_evaluations:first?{}:{D1:evaluation},
          new_routes:first?[{hypothesis:'Parser skips the first row',mechanism:'Trace header',target:'CSV',
            steps:['Inspect','Check'],progress_signal:'Header present',abandon_when:'Header verified',evidence_ids:[],evaluation}]:[]};
        if (!first && switchRoute) {
          reply.contrast={dimension:'target',reason:'Check delimiter handling instead of header detection'};
          reply.new_routes.push({hypothesis:'Bad delimiter',mechanism:'Trace boundary',target:'Tokenizer',
            steps:['Read separator','Check'],progress_signal:'Boundary found',abandon_when:'Delimiter valid',
            evidence_ids:[],evaluation:{...evaluation,suitability:0.9}});
        }
        yield {type:'block-end',block:{type:'text',text:JSON.stringify(reply)}};
        yield {type:'finish',reason:{kind:'stop'}};
      });
    }}
  };
  const hooks=installFull(ctx,{input:{maxRequests:20},root:dir.path,entries:new Map(),stateFor:()=>entry,persist});
  const step={agent:{},messages:[],signal:new AbortController().signal};
  const raw=JSON.stringify({evidence:{id:'E1',tool:'read',stdout:'useful source',complete:true,executed:true}});
  await writeFile(path.join(dir.path,'E1.json'),raw);
  full.planner.queue('initial',[]);
  await hooks.beforeStep(step);
  assert.equal(full.planner.state.active,'D1',full.planner.state.lastError);
  for(let n=1;n<=10;n++){
    const exec={name:'kz_history',agent:step.agent,callId:'c'+n,signal:step.signal};
    full.state.usage.requests++;
    const result=await handlers['tools/execute'](exec,()=>tools.kz_history.execute({id:'E1'},exec));
    assert.equal(result.text,raw);
    await hooks.beforeStep(step);
    assert.equal(requests.length,n<4?1:2);
  }
  assert.equal(full.planner.state.revision,2,full.planner.state.lastError);
  const route=switchRoute?'D2':'D1';
  assert.equal(full.planner.state.active,route);
  assert.equal(full.clock.state.steps,0);
  assert.equal(full.state.usage.tools,10);
  assert.equal(full.state.usage.roles.semantic_planner,2);
  assert.equal(full.state.usage.requests,12);
  assert.match(requests[1].system,/archived pages/);
  const advice=full.panel(entry.policy).result.semantic_planner.history_review;
  assert.match(advice.planner_advice,/check input/);
  assert.deepEqual(advice.revisited,[{id:'E1',offset:0}]);
  full.planner.active().executions++;
  assert.equal(full.panel(entry.policy).result.semantic_planner.history_review,undefined);
  const pin={policy:policy(3),policyId:full.planner.reviewPolicyId};
  const receipt=timingExposure(events,pin);
  assert.deepEqual(receipt.executedReasons,['repeated_history_reads']);
  assert.equal(receipt.historySwitches,Number(switchRoute));
  assert.equal(receipt.historyResponses,1);
  assert.equal(receipt.differentFromFixed,1);
  assert.deepEqual(receipt.historyFollowups,[{revision:2,switched:switchRoute,firstTool:'kz_history',
    repeatLookups:6,nextNativeEvidence:null}]);
  const afterAction=timingExposure([...events,
    {event:'semantic_route_action',callId:'new',route_id:route},
    {event:'outcome',callId:'new',evidence:{callId:'new',id:'E2',complete:true,executed:true}},
    {event:'semantic_route_observation',callId:'new',route_id:route,complete:true,evidence_id:'E2'}
  ],pin);
  assert.equal(afterAction.historyFollowups[0].nextNativeEvidence,'E2');
  const cancelled=events.slice(0,events.findLastIndex(e=>['semantic_route_selected','semantic_route_switched'].includes(e.event)));
  assert.equal(timingExposure(cancelled,pin).differentFromFixed,0);
  const unbilled=events.filter(e=>e.event!=='request_admitted');
  assert.throws(()=>timingExposure(unbilled,pin),/admission/);
  const wrong=structuredClone(events);
  wrong.find(e=>e.event==='history_read').page.offset=8000;
  assert.throws(()=>timingExposure(wrong,pin),/unbound/);
});
