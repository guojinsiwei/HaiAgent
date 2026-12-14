import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {mkdtempDisposable,mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import {Context} from '@deepseek-ai/cordis';
import {agentEvents} from '@deepseek-ai/dsh-agent';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import {createScope} from '@deepseek-ai/dsh-scope';
import {Session} from '@deepseek-ai/dsh-session';
import * as plugin from '../src/plugin.mjs';
import {FullTask} from '../src/full-task.mjs';
import {installFull} from '../src/full-integration.mjs';
import {configuration,Policy} from '../src/policy.mjs';
import {makeWorkflow} from '../src/workflow.mjs';

const build = nodes => makeWorkflow({version:1,branches:{monitor_stalled:nodes}});
const alternatives = [
  {hypothesis:'Heading absent from input',mechanism:'Check input table',target:'Input table'},
  {hypothesis:'Renderer drops first row',mechanism:'Trace rendered rows',target:'Renderer'}
];
const probe = {tool:'read',arguments:{file_path:'example.csv'}};
const comparison = {choice:2,assessment:'unresolved',evidence_ids:[],check:'Inspect first source row',
  continue_if:'Heading present in source',switch_if:'Heading missing from source',probe};

function nativePlan(p, route, bindCheck) {
  const proposed = {id:p.next_route_id,...route,steps:[bindCheck?comparison.check:'Check the row','Verify output'],
    progress_signal:bindCheck?comparison.continue_if:'Heading appears',abandon_when:bindCheck?comparison.switch_if:'No change',
    evidence_ids:['E1']};
  return {routes:[proposed],reason:'Try selected cause',selected_route_id:proposed.id,evidence_ids:['E1'],
    evaluations:[...p.routes,proposed].map(r=>({route_id:r.id,suitability:r.id===proposed.id?1:0,
      disposition:'retain',reason:'Public observation',evidence_ids:['E1']})),
    contrast:{dimension:'mechanism',previous:p.routes.find(r=>r.id===p.active_route_id).mechanism,
      next:proposed.mechanism,reason:'Investigate a different implementation stage'}};
}

async function exercise(nodes, options={}) {
  await using directory = await mkdtempDisposable(path.join(tmpdir(),'delta2-step-'));
  const config=configuration({semanticPlannerEnabled:true,monitorEnabled:false});
  const full=new FullTask(config);
  const entry={id:'offline',full,policy:new Policy(config)};
  const current={id:'D1',status:'active',hypothesis:'Wrong delimiter',mechanism:'Change delimiter',target:'Parser',
    steps:['Inspect','Verify'],evidence_ids_observed:['E1','E2'],executions:2,reviewed_at:0};
  Object.assign(full.planner.state,{active:'D1',phase:'solving',revision:1,nextRouteId:2,routes:[current]});
  full.state.taskGoal='Fix the heading in the exported CSV';
  full.state.route={provider:'offline',model:'fixture'};
  for(const id of ['E1','E2'])full.state.evidence[id]={id,tool:'read',executed:true,complete:true,
    semanticRoute:'D1',exitCode:0,stdout:'heading absent from export'};
  full.planner.monitor({verdict:'stalled',evidence_ids:['E1','E2']},full.state.evidence);
  const history=[],events=[],handlers=new Map();
  const controller=new AbortController();
  const ctx={on(name,handler){handlers.set(name,handler);},tools:{register(){}},llm:{
    stream(request){
      return handlers.get('llm/stream')(request,async function*(){
        const p=JSON.parse(request.messages[0].content[0].text), role=request.sessionId.split(':').at(-2);
        assert.deepEqual(request.tools,[]);
        history.push({role,p});
        let answer;
        if(role==='delta2_propose') {
          if(options.abort)controller.abort();
          if(options.interrupt)throw new SyntaxError('truncated SSE envelope');
          answer={routes:options.invalidProposal?[]:alternatives};
        } else if(role==='delta2_compare') {
          answer=options.compare??comparison;
        } else if (p.delta2_routes) {
          answer={choice:options.breakBinding ? 1 : 2,steps:['Inspect changed boundary','Run public check'],
            suitability:0.8,dimension:'mechanism',reason:'Isolate the rendering boundary',
            evidence_ids:['E2'],progress_signal:'Heading exported',abandon_when:'No change'};
        } else {
          answer=nativePlan(p,{hypothesis:'Output path stale',mechanism:'Check output file',target:'Output'},false);
          if (p.trigger.delta2Followup)answer.delta2_review={
            evidence_id:'E3',assessment:'switch',reason:'Source heading is missing, so the renderer premise no longer applies'};
        }
        yield {type:'block-end',block:{type:'text',text:options.badJson && role==='delta2_propose' ? '{' : JSON.stringify(answer)}};
        yield {type:'usage',usage:{inputTokens:11,outputTokens:4}};
        yield {type:'finish',reason:{kind:'stop'}};
      });
    }
  }};
  const hooks=installFull(ctx,{root:directory.path,input:{maxRequests:options.budget??20},
    stateFor:()=>entry,entries:new Map(),snapshot:build(nodes),
    persist:(_,event,detail)=>events.push({event,...structuredClone(detail)})});
  const saved=[process.env.HLD_PLANNER_PROTOCOL,process.env.KZ_APPWORLD];
  try {
    delete process.env.HLD_PLANNER_PROTOCOL;delete process.env.KZ_APPWORLD;
    await hooks.beforeStep({agent:{},messages:[],signal:controller.signal});
    if(options.runFollowup) {
      full.planner.dispatch({callId:'r3',name:'read',arguments:probe.arguments,turn:5});
      const row={id:'E3',tool:'read',turn:5,callId:'r3',complete:true,executed:true,stdout:'Source heading missing'};
      full.state.evidence.E3=row;
      full.planner.observe(row);
      full.clock.state.steps+=config.semanticPlannerCooldown;
      await hooks.beforeStep({agent:{},messages:[],signal:controller.signal});
    }
  }finally{
    for(const [i,key] of ['HLD_PLANNER_PROTOCOL','KZ_APPWORLD'].entries()){
      if(saved[i]===undefined)delete process.env[key];else process.env[key]=saved[i];
    }
  }
  return {full,history,events};
}

test('same state, empty experience: seed and offspring execute different registered routes and all roles are metered',async()=>{
  const seed=await exercise(['plan']), child=await exercise(['propose','compare','plan']);
  assert.equal(seed.full.planner.active().hypothesis,'Output path stale');
  assert.equal(child.full.planner.active().hypothesis,alternatives[1].hypothesis);
  assert.deepEqual(child.history.map(r=>r.role),['delta2_propose','delta2_compare','semantic_planner']);
  assert.equal(Object.hasOwn(child.history[2].p,'memories'),false);
  assert.deepEqual(child.history[2].p.active_route,{hypothesis:'Wrong delimiter',mechanism:'Change delimiter',target:'Parser'});
  assert.equal(child.full.state.usage.requests,3);
  assert.equal(child.full.state.usage.inputTokens,33);
  assert.equal(child.full.state.usage.outputTokens,12);
  assert.equal(child.events.filter(r=>r.event==='delta2_workflow_executed').at(-1).routeId,'D2');
  assert.equal(child.full.planner.active().steps[0],comparison.check);
  const call={callId:'r3',name:'read',arguments:probe.arguments,turn:5};
  child.full.planner.dispatch(call);
  assert.ok(!Object.hasOwn(child.full.planner.view().active_route.delta2Comparison,'inFlight'));
  child.full.planner.observe({id:'E3',tool:'read',turn:5,callId:'r3',complete:true,executed:true,stdout:'First row is Header'});
  assert.deepEqual(child.full.planner.active().delta2Comparison.receipt,{evidenceId:'E3',routeId:'D2'});
  assert.deepEqual(child.full.planner.state.pending,{kind:'route_window',evidence_ids:['E3'],delta2Followup:true});
  const shorter=await exercise(['propose','plan']);
  assert.deepEqual(shorter.history.map(r=>r.role),['delta2_propose','semantic_planner']);
  assert.equal(shorter.full.planner.active().mechanism,alternatives[1].mechanism);
});

test('an actual matched check reopens selection once and can switch to another semantic route',async()=>{
  const {events,full,history}=await exercise(['propose','compare','plan'],{runFollowup:true});
  assert.deepEqual(history.map(row=>row.role),['delta2_propose','delta2_compare','semantic_planner','semantic_planner']);
  assert.equal(history.at(-1).p.evidence.E3.stdout,'Source heading missing');
  assert.equal(full.planner.active().id,'D3');
  assert.equal(full.planner.state.pending,null);
  const follow=events.find(row=>row.event==='delta2_followup_reviewed');
  assert.equal(follow.routeId,'D3');
  assert.equal(follow.evidenceId,'E3');
  assert.equal(follow.assessment,'switch');
});

test('insufficient headroom preserves seed planning and its Solver slot',async()=>{
  const {events,full,history}=await exercise(['propose','compare','plan'],{budget:3});
  assert.equal(history.length,1);assert.equal(full.state.usage.requests,1);
  assert.equal(events.some(r=>r.event==='delta2_workflow_executed'),false);
  assert.ok(events.find(r=>r.event==='delta2_workflow_skipped'));
});

test('malformed program nodes fall back without credit or partial route creation',async()=>{
  for(const [options,node] of [[{invalidProposal:true},'propose'],[{badJson:true},'propose'],
    [{compare:{...comparison,assessment:'provisionally_supported',evidence_ids:['E99']}},'compare'],
    [{breakBinding:true},'plan']]) {
    const {events,full}=await exercise(['propose','compare','plan'],options);
    assert.equal(full.planner.active().hypothesis,'Output path stale');
    assert.equal(full.planner.state.nextRouteId,3);
    assert.equal(events.some(r=>r.event==='delta2_workflow_executed'),false);
    assert.equal(events.find(r=>r.event==='delta2_workflow_fallback').node,node);
  }
});

test('cancelled and interrupted requests never enter the next node or fallback call',async()=>{
  for(const options of [{abort:true},{interrupt:true}]) {
    const {events,full,history}=await exercise(['propose','compare','plan'],options);
    assert.equal(history.length,1);assert.equal(full.planner.active().id,'D1');
    assert.ok(!events.some(r=>['delta2_workflow_executed','delta2_workflow_fallback'].includes(r.event)));
  }
});

test('normal DSH plugin entry pins the seed and rejects resuming a different graph',async()=>{
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'delta2-resume-'));
  const workspace=path.join(dir.path,'task'),auditDir=path.join(dir.path,'audit'),file=path.join(dir.path,'graph.json');
  await mkdir(workspace);
  async function start(snapshot,filename=file){
    await writeFile(filename,JSON.stringify(snapshot));
    const ctx=new Context();
    try {
      await ctx.plugin(LlmRuntime);await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
      await ctx.plugin(plugin,{workspace,auditDir,semanticPlannerEnabled:true,delta2Workflow:filename});
      const session=Session.create('delta2-resume-test'),agent={id:session.id,session,status:'running'};
      agent.ctx=createScope(ctx,agent).ctx;
      await agentEvents(ctx,agent).waterfall('agent/pre-step',
        {agent,turn:1,step:1,signal:new AbortController().signal,messages:[]},async()=>({kind:'enter',messages:[]}));
      const journal=(await readdir(auditDir)).find(name=>name.endsWith('.jsonl'));
      const rows=(await readFile(path.join(auditDir,journal),'utf8')).trim().split('\n').map(JSON.parse);
      return rows.filter(row=>row.event==='delta2_workflow_loaded').at(-1);
    }finally{await ctx.fiber.dispose();}
  }
  const seed=build(['plan']), pin=await start(seed);
  assert.equal(pin.workflowId,seed.id);
  assert.match(pin.sourceHash,/^[0-9a-f]{64}$/);
  assert.equal((await start(seed)).baseConfigId,pin.baseConfigId);
  await assert.rejects(start(build(['propose','plan'])),/configuration mismatch/);
});
