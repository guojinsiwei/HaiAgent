import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {FullTask} from '../src/full-task.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {parsePolicy,seedPolicy,featuresFor,decide} from '../src/evolved-policy.mjs';
import {historyPage} from '../src/history-review.mjs';
import {applyEvolution} from '../src/harness-step.mjs';
import {configuration,Policy} from '../src/policy.mjs';
import {installFull} from '../src/full-integration.mjs';
import {trialDecisions} from '../evolution/trials.mjs';
import {bootstrap} from '../evolution/cycle.mjs';
import {assess,learnFeedback} from '../evolution/feedback.mjs';
import {propose} from '../evolution/induce.mjs';

const scope='sha256:'+'a'.repeat(64);
const config=reviewTimingPolicy=>configuration({semanticPlannerEnabled:true,monitorEnabled:false,reviewTimingPolicy});
test('a deferred periodic review survives restore and costs at most one Solver turn',()=>{
  const p=parsePolicy({...seedPolicy(),rules:[{action:'continue',when:[
    {feature:'history',op:'lte',value:0},{feature:'inspections',op:'gte',value:2}]}]});
  const cfg={...config(p),semanticRouteWindow:2};
  const pl=new SemanticPlanner(cfg),base=new Policy(cfg);
  pl.state.routes.push({id:'D1',executions:0,evidence_ids_observed:['E1','E2']});
  pl.select('D1',0,{});
  pl.active().executions=2;
  pl.state.timing.receipts=['E1','E2'];
  const evidence=Object.fromEntries(['E1','E2'].map(id=>[id,{id,key:id,tool:'read',category:'read',
    complete:true,executed:true,before:scope,after:scope}]));
  pl.tick(base,evidence,[],3);
  assert.ok(pl.due(3));
  applyEvolution(pl,{clock:3,scope,tools:2});
  assert.equal(pl.due(3),false);
  const restored=new SemanticPlanner(cfg,structuredClone(pl.state));
  restored.tick(base,evidence,[],3);
  applyEvolution(restored,{clock:3,scope,tools:3});
  assert.ok(restored.due(3));
  restored.queue('failed_check_loop',['E2']);
  restored.tick(base,evidence,[],3);
  applyEvolution(restored,{clock:3,scope,tools:3});
  assert.equal(restored.state.pending.kind,'failed_check_loop');
});

test('positions without effective interventions, one lucky gain, losses or two failed savings cannot promote',()=>{
  const row=(task,a,b,tokens=60)=>({task,before:{score:a,tokens:90},after:{score:b,tokens},interventions:[{}]});
  assert.equal(assess([row('a',1,1),row('b',1,1)]).promote,true);
  for (const rows of [[row('a',0,1)], [row('a',0,0),row('b',0,0)],
    [row('a',1,1),row('b',1,1),row('c',1,0)], [row('a',1,1),{...row('b',0,1),interventions:[]}],
    [row('a',1,1),row('b',1,1,100)]]) assert.equal(assess(rows).promote,false);
});

test('only a sustained loop over unchanged native pages justifies learning to revisit a competitor',()=>{
  const row=(i,k)=>({id:'E'+i,key:'k'+k,tool:'read',category:'read',executionStatus:'native_tool_returned',
    executed:true,complete:true,before:scope,after:scope,stdout:'body '+k});
  const points=rows=>[4,5].map(n=>({routeId:'D1',revision:2,clock:n,action:'continue',
    features:featuresFor({rows:rows.slice(0,n),actions:n,alternatives:1})}));
  const labels=rows=>learnFeedback(['a','b'].map(task=>({task,incumbentOpportunities:points(rows),interventions:[]})));
  const repeated=[1,2,3,4,5].map(i=>row(i,i%2)), normal=[1,2,3,4,5].map(i=>row(i,i));
  const {policy}=propose(seedPolicy(),labels(repeated));
  assert.equal(policy.rules[0].action,'revisit');
  assert.equal(decide(policy,points(normal)[0].features).action,'continue');
  assert.deepEqual(labels(normal),[]);
  for(const change of [{stdout:'changed'},{key:'new'},{displayPartial:true},{after:'sha256:'+'b'.repeat(64)}])
    assert.deepEqual(labels(repeated.with(4,{...repeated[4],...change})),[]);
});

test('cold-start contrast is resolved from currently retained routes and protects newly recovered checks',()=>{
  const policy=bootstrap().proposal.policy;
  function probe(status='retain',recovered=false,missing=false) {
    const pl=new SemanticPlanner(config(policy));
    pl.state.routes.push({id:'D1',executions:0,evidence_ids_observed:[]},
      {id:'D2',status:'ready',evaluation:{disposition:status,suitability:.8}});
    pl.select('D1',0,{});
    pl.active().executions=2;
    pl.state.timing.receipts=['E1','E2'];
    pl.state.timing.checks={E1:[{scope:'result',passed:false}],E2:[{scope:'result',passed:recovered}]};
    const evidence=Object.fromEntries(['E1','E2'].map(id=>[id,{id,key:'test',tool:'bash',category:'test',
      complete:true,executed:true,exitCode:0,before:scope,after:scope}]));
    if(missing)delete evidence.E2;
    for(let i=1;i<=4;i++)pl.observeHistory(historyPage(i%2?'E1':'E2',0,'same','p'+i,scope,{tools:i+2,requests:i+3}));
    applyEvolution(pl,{clock:3,tools:6,scope,evidence});
    return pl.drain().find(e=>e.event==='harness_decision');
  }
  assert.equal(probe().action,'revisit');
  assert.equal(probe('retire').action,'compare');
  assert.equal(probe('retain',true).features.progress,1);
  assert.equal(probe('retain',true).action,'continue');
  assert.equal(probe('retain',false,true),undefined);
});
test('stall evidence can reject a repeated review but a read by itself never proves a lost pass',()=>{
  const features=featuresFor({history:{repeats:2,pages:[{id:'E1'}]}});
  const p={task:'fixture',interventions:[],incumbentOpportunities:[],
    followUps:[{features,repeated:1,baseline:'continue'}],after:{score:0}};
  assert.equal(learnFeedback([p])[0].preferred,'continue');
  assert.deepEqual(learnFeedback([{...p,after:{score:1}}]),[]);
});

const evaluation=(suitability)=>({suitability,disposition:'retain',reason:'test the parser',evidence_ids:[]});
const route=(target,n)=>({hypothesis:'Check '+target,mechanism:'Trace '+target,target,steps:['Inspect','Test'],
  progress_signal:'test passes',abandon_when:'input ruled out',evidence_ids:[],evaluation:evaluation(n)});

for(const mode of ['review','compare','revisit','missing','budget'])test('tool to Planner and back: '+mode,async t=>{
  const prior=process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL='3';
  t.after(()=>{if(prior===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=prior;});
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'v8-integration-'));
  const cold=bootstrap().proposal.policy;
  const action=mode==='missing'?'compare':mode==='budget'?'review':mode;
  const policy=parsePolicy({...cold,rules:cold.rules.map(r=>({...r,action}))});
  const cfg=config(policy),full=new FullTask(cfg);
  const entry={id:'fixture',rawDir:dir.path,full,policy:new Policy(cfg)};
  full.state.taskGoal='Fix a parser.';
  full.state.route={provider:'offline',model:'fixture'};
  const events=[],handlers={},tools={},requests=[];
  const persist=(e,event,detail)=>events.push(structuredClone({event,...detail}),...structuredClone(e.full.planner.drain()));
  const ctx={on(n,fn){handlers[n]=fn;},tools:{register(t){tools[t.name]=t;}},
    llm:{stream(opts){return handlers['llm/stream'](opts,async function*(){
      requests.push(opts);
      const first=requests.length===1;
      const answer={task_model:{problem:'parse',environment:'CSV',unknowns:[]},
        reason:'test delimiter',evidence_ids:[],
        existing_evaluations:first?{}:mode==='revisit'?{D1:evaluation(.4),D2:evaluation(.9)}:{D1:evaluation(.8)},
        new_routes:first?[route('header',.9),route('separator',.3)]:mode==='compare'?[route('encoding',.5)]:[]};
      if(mode==='revisit' && !first)answer.contrast={dimension:'target',reason:'separator needs checking'};
      yield {type:'block-end',block:{type:'text',text:JSON.stringify(answer)}};
      yield {type:'finish',reason:{kind:'stop'}};
    });}}};
  const hooks=installFull(ctx,{input:{maxRequests:mode==='budget'?6:20},root:dir.path,entries:new Map(),stateFor:()=>entry,persist});
  const step={agent:{},messages:[],signal:new AbortController().signal};
  const raw=JSON.stringify({evidence:{id:'E1',tool:'read',stdout:'row',complete:true,executed:true}});
  await writeFile(path.join(dir.path,'E1.json'),raw);
  full.planner.queue('initial',[]);
  await hooks.beforeStep(step);
  assert.equal(full.planner.state.active,'D1',full.planner.state.lastError);
  for(let i=1;i<=(mode==='budget'?4:10);i++){
    const exec={name:'kz_history',agent:step.agent,callId:'c'+i,signal:step.signal};
    full.state.usage.requests++;
    const body=await handlers['tools/execute'](exec,()=>tools.kz_history.execute({id:'E1'},exec));
    assert.equal(body.text,raw);
    await hooks.beforeStep(step);
  }
  assert.equal(full.clock.state.steps,0);
  assert.equal(requests.length,mode==='budget'?1:2);
  const applied=trialDecisions(events,seedPolicy(),policy);
  if(mode==='budget'||mode==='missing'){
    assert.deepEqual(applied,[]);
    assert.equal(full.planner.state.active,'D1');
    if(mode==='missing')assert.match(full.planner.state.lastError,/explicit evaluations/);
    return;
  }
  assert.equal(applied.length,1,full.planner.state.lastError);
  assert.equal(applied[0].action,action);
  assert.equal(full.planner.state.active,mode==='revisit'?'D2':'D1');
  if(mode==='compare')assert.equal(full.planner.state.routes.length,3);
  if(mode==='revisit')assert.match(requests[1].system,/retained route D2/);
  assert.equal(full.panel(entry.policy).result.semantic_planner.history_review.planner_advice,'test delimiter');
  assert.ok(!JSON.stringify(requests[1]).includes('decisionId'));
});
