// Called by test_runtime.py against its newly built candidate directory.
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {join} from 'node:path';
const dir=process.env.TEST_R12;
const mod=name=>import(pathToFileURL(join(dir,'frozen_delta',name+'.mjs')));
const {buildSelector,modelId}=await mod('selector12');
const {SemanticPlanner}=await mod('semantic-planner');
const {executeWorkflow}=await mod('workflow10');
const {workflow}=JSON.parse(readFileSync(join(dir,'policy.json')));
process.env.HLD_PLANNER_PROTOCOL='3';

test('weighted cosine, stable ties, per-cluster threshold and no signal',()=>{
  const steps=['decompose','deepen','execute_4'];
  const c={id:1,center:{a:1},steps};
  const make=(...clusters)=>buildSelector({weights:{a:3,b:1},min_similarity:.8,clusters},['a','b']);
  const obs={a:1,b:1};
  const top=make(c,{...c,id:2})(obs);
  assert.equal(top.id,1);
  assert(Math.abs(top.score-Math.sqrt(.75))<1e-12);
  assert.deepEqual(top.steps,steps);
  assert.equal(make({...c,min_similarity:.9},{...c,id:2})(obs).reason,'below_threshold');
  assert.equal(make(c)({}).reason,'no_signal');
  assert.equal(make()(obs).reason,'no_clusters');
  assert.equal(make(c)(obs,'opening').reason,'no_clusters');
  assert.throws(()=>make({...c,phase:'stale'}),/phase/);
  for(const bad of [['deepen','execute_2'],['propose','switch'],['shell','execute_2']])
    assert.throws(()=>make({...c,steps:bad}),/Invalid R12/);
});

function setup(taskGoal){
  const p=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,
    semanticPlannerCooldown:4,semanticMaxRoutes:12});
  const s={evidence:{},scope:'sha256:abc',taskGoal,route:true,usage:{requests:10}};
  const route={hypothesis:'integer overflow',mechanism:'count bits',target:'parser',
    steps:['read','evaluate'],progress_signal:'offset found',abandon_when:'within bounds',evidence_ids:[]};
  p.queue('initial');
  p.accept({new_routes:[{...route,evaluation:{disposition:'retain',suitability:1,reason:'start',evidence_ids:[]}}],
    task_model:{problem:'overflow',environment:'cli',unknowns:[]},
    existing_evaluations:{},reason:'start',evidence_ids:[]},{},0);
  function act(i){
    const callId='r'+i;
    p.dispatch({name:'read',callId});
    const r={id:'E'+i,callId,executed:true,tool:'read',command:'read',key:'x',stdout:'value',
      before:s.scope,after:s.scope,complete:true};
    p.observe(r);
    s.evidence[r.id]=r;
  }
  for(let i=1;i<=5;i++)act(i);
  p.queue('route_window');
  const calls=[],events=[],notices=[];
  const entry={policy:{state:{}},full:{state:s,planner:p,memory:{recall:()=>[{id:'M1'}]},
    jobs:{active:()=>[]},goals:{view:()=>[]},notice:x=>notices.push(x)}};
  async function ask(_,ctx){
    calls.push(ctx);
    return {challenge:{premise:'signedness',test:'check negative boundary'},
      decompose:{subgoal:'find first discrepancy',acceptance:'bytes differ'},
      propose:{...route,viable:true,hypothesis:'slicing mismatch',mechanism:'align padding',reason:'boundary'}}[ctx.operation];
  }
  const run=(clock=8,policy=workflow)=>executeWorkflow(entry,policy,clock,400,ask,
    (name,detail)=>events.push({name,...detail}));
  return {p,s,run,act,calls,events,notices};
}

test('deepens the live route, sets a falsifiable check and hands back after two actions',async()=>{
  const {p,run,act,calls,notices,events}=setup('inspect');
  const rev=p.state.revision;
  assert(await run());
  assert.equal(events[0].model,modelId);
  assert.equal(events[0].cluster,'inspect');
  assert.deepEqual(calls[0].applicable_memory,[{id:'M1'}]);
  assert.equal(p.state.active,'D1');
  assert.equal(p.state.revision,rev);
  assert.match(notices[0],/check negative boundary/);
  act(6);assert(await run(9));
  act(7);assert.equal(await run(10),false);
  assert.equal(calls.length,1);
  assert.equal(p.state.pending.kind,'route_window');
});
test('new proposal is executed via the native planner and bound to the next tool',async()=>{
  const {p,s,run,act,calls}=setup('fix');
  assert(await run());
  assert.equal(p.state.active,'D2');
  assert.deepEqual(calls.map(c=>c.operation),['decompose','propose']);
  act(6);assert.equal(s.evidence.E6.semanticRoute,'D2');
  p.queue('failed_check_loop');
  assert.equal(await run(9),false);
  assert.equal(p.state.pending.kind,'failed_check_loop');
});
test('native fallbacks incur zero planning calls',async()=>{
  for(const [goal,reason] of [['','continue'],['inspect and fix','below_threshold'],['inspect','budget'],
      ['inspect','mandatory_native_replan']]){
    const {s,p,run,calls,events}=setup(goal);
    if(reason==='budget')s.usage.requests=399;
    if(reason==='mandatory_native_replan')p.queue('failed_check_loop');
    assert.equal(await run(),false);
    assert.equal(calls.length,0);
    assert.equal(events[0].reason,reason);
    assert.equal(p.state.active,'D1');
  }
});
test('an ordinary receipt does not request a review, urgent replans stay native',async()=>{
  const {p,run,calls}=setup('fix');
  p.state.pending=null;
  assert.equal(await run(),false);
  p.queue('failed_check_loop');
  assert.equal(await run(10),false);
  assert.equal(calls.length,0);
});
test('model binding mismatch is detected before planning',async()=>{
  const {run}=setup('fix');
  await assert.rejects(run(8,{rules:[{model_sha256:'another model'}]}),/r12_model_mismatch/);
});

// Run the actual native beforeStep -> initial planning -> accepted route ->
// transfer hook. Only stream responses and the outside agent are fixtures.
async function opening(taskGoal,stale=false){
  const {installFull}=await mod('full-integration');
  const {FullTask}=await mod('full-task');
  const {Policy}=await mod('policy');
  const full=new FullTask({semanticPlannerEnabled:true,monitorEnabled:false});
  const entry={id:'offline',full,policy:new Policy(full.config)};
  const s=full.state,p=full.planner;
  s.taskGoal=taskGoal;
  s.route={provider:'offline',model:'fixture'};
  const calls=[],events=[];
  const route={hypothesis:'parameter error',mechanism:'trace argument types',target:'input',
    steps:['read','evaluate'],progress_signal:'expected type',abandon_when:'types correct',evidence_ids:[]};
  const rating=suitability=>({disposition:'retain',suitability,reason:'initial',evidence_ids:[]});
  const initial={new_routes:[{...route,evaluation:rating(.5)},
    {...route,hypothesis:'encoding error',mechanism:'trace bytes',evaluation:rating(.9)}],
    task_model:{problem:'error',environment:'cli',unknowns:[]},existing_evaluations:{},reason:'start',evidence_ids:[]};
  const ctx={on(){},tools:{register(){}},llm:{async *stream(request){
    const payload=JSON.parse(request.messages[0].content[0].text);
    calls.push(payload);
    const answer=payload.stage==='initial_plan'?initial:payload.operation==='challenge'?
      {premise:'unicode',test:'inspect bytes of a non-ASCII argument'}:
      {...route,viable:true,hypothesis:'numeric overflow',mechanism:'check signed range',reason:'boundary'};
    yield {type:'block-end',block:{type:'text',text:JSON.stringify(answer)}};
    yield {type:'finish',reason:{kind:'stop'}};
  }}};
  const host=installFull(ctx,{input:{trainingPolicy:{workflow}},root:join(dir,'workspace'),
    stateFor:()=>entry,persist:(_,name,details)=>events.push({name,...details})});
  await host.refresh(entry);
  const step=()=>host.beforeStep({agent:{},signal:new AbortController().signal});
  const act=i=>{
    const callId='read'+i;
    p.dispatch({name:'read',callId});
    const r={id:'E'+i,callId,executed:true,tool:'read',command:'read',key:callId,stdout:'value',
      before:s.scope,after:s.scope,complete:true};
    p.observe(r);
    s.evidence[r.id]=r;
    full.clock.state.steps=i;
  };
  for(let i=1;i<=8;i++)act(i);
  assert.equal(p.state.phase,'planning');
  assert.equal(p.state.active,null);
  if(stale)s.evidence.E8.after='sha256:older';
  s.evidence.E9={...s.evidence.E8,id:'E9',callId:'kz-critic-9'};
  s.evidence.E10={...s.evidence.E8,id:'E10',callId:'kz-rollback-10'};
  s.evidence.E11={...s.evidence.E8,id:'E11',callId:'job',jobStage:'queued'};
  await step();
  return {s,p,events,calls,act,step};
}
test('first native selection may be D2, and initial cooldown does not hide the fork',async()=>{
  const {p,calls,events,step,act,s}=await opening('fix');
  assert.equal(p.state.active,'D2');
  assert.equal(p.state.totalVisited,0);
  assert.equal(p.state.lastAttemptClock,8);
  assert.equal(calls[1].operation,'challenge');
  assert.deepEqual(calls[1].observations.map(o=>o.id),['E2','E3','E4','E5','E6','E7','E8']);
  assert.deepEqual(events.filter(e=>e.name==='transfer_decision').map(e=>[e.phase,e.cluster,e.anchor]),
    [['opening','start','E8']]);
  await step();
  assert.equal(calls.length,2);
  act(12);assert.equal(s.evidence.E12.semanticRoute,'D2');
  await step();
  act(13);await step();
  assert.equal(events.filter(e=>e.name==='transfer_decision').length,1);
});
test('opening pivot changes first real action from D2 to D3 without leaking reconnaissance',async()=>{
  const {p,calls,step,act,s}=await opening('inspect');
  assert.equal(calls[1].operation,'propose');
  assert.equal(p.state.active,'D3');
  assert.equal(p.state.totalVisited,0);
  await step();
  assert.equal(calls.length,2);
  act(12);
  assert.equal(s.evidence.E12.semanticRoute,'D3');
  for(let i=13;i<=15;i++){act(i);await step();}
  act(18);p.queue('route_window');await step();
  assert.equal(calls.at(-1).operation,'challenge');
  assert.deepEqual(calls.at(-1).observations.map(o=>o.id),['E12','E13','E14','E15','E18']);
});
test('scope changes and unmatched openings leave the accepted native plan intact',async()=>{
  for(const stale of [true,false]){
    const {p,events,calls,step}=await opening(stale?'fix':'inspect and fix',stale);
    await step();
    assert.equal(p.state.active,'D2');
    assert.equal(calls.length,1);
    assert.equal(events.filter(e=>e.name==='transfer_decision').length,stale?0:1);
    assert.equal(p.state.evolution10.attempts,0);
  }
});
