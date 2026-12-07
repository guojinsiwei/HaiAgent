import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdir,mkdtemp,writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {installFull} from '../src/full-integration.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

const knownUsage={inputTokens:100,outputTokens:40,cacheReadTokens:0,cacheWriteTokens:0};
const invalid={complete:true,reason:'Check passed',evidence_ids:['E1'],checks:[],missing_steps:[]};
const valid=p=>({complete:true,reason:'The supplied public assertion verifies the required sum.',evidence_ids:['E1'],
  checks:[{requirement_ids:p.requirement_catalog.map(q=>q.id),evidence_id:'E1',field:'stdout',quote:'independent sum=6',reason:'The saved result is compared with the public arithmetic rule.'}],missing_steps:[]});
const costPolicy={provider:'fixture',model:'fixture',priceBasis:'synthetic fixed test price',limitCny:5,maxInputTokens:128000,maxOutputTokens:16384,inputPerMillion:2,outputPerMillion:8};

async function fixture(t,options={}) {
  const old=process.env.HLD_CLI_CRITIC;process.env.HLD_CLI_CRITIC='1';
  t.after(()=>{if(old===undefined)delete process.env.HLD_CLI_CRITIC;else process.env.HLD_CLI_CRITIC=old;});
  const runtime=fileURLToPath(new URL('../.runtime/',import.meta.url));await mkdir(runtime,{recursive:true});
  const root=await mkdtemp(path.join(runtime,'cli-protocol-'));await writeFile(path.join(root,'result.json'),'{"sum":6}');
  const handlers=new Map(),events=[],requests=[],controller=new AbortController();
  const config={criticEnabled:true,monitorEnabled:false,semanticPlannerEnabled:false,maxRequests:400,maxTools:600};
  const e={id:'protocol-fixture',full:new FullTask(config),policy:new Policy(config)};
  const agent={steer(){}};e.agent=agent;
  e.full.state.taskGoal='Save result.json containing the sum of [1,2,3] and verify that its saved contents equal 6.';
  e.full.state.route={provider:'fixture',model:'fixture',maxTokens:2048};
  e.full.state.usage.requests=options.initialRequests??0;
  if(options.pending)e.full.state.cost={spentUpperCny:0,pendingUpperCny:1,uncertainAttempts:0,attempts:0};
  const ctx={on(n,h){handlers.set(n,h);},tools:{register(){}},llm:{stream(o){
    return handlers.get('llm/stream')(o,async function*(){
      const p=JSON.parse(o.messages[0].content[0].text),i=requests.length;requests.push(p);
      if(options.network)throw Error('fixture transport failed after dispatch');
      const value=options.reply?options.reply(p,i):i===0?invalid:valid(p);
      yield {type:'block-end',block:{type:'text',text:options.raw??JSON.stringify(value)}};
      if(options.usage!==null)yield {type:'usage',usage:options.usage??knownUsage};
      if(options.abort)controller.abort();
      yield {type:'finish',reason:{kind:'stop'}};
    });
  }}};
  const hooks=installFull(ctx,{input:{...config,...(options.cost?{costPolicy}:{})},root,stateFor:()=>e,entries:new Map([[e.id,e]]),persist(_e,event,data){
    events.push({event,...structuredClone(data),snapshot:structuredClone(e.full.snapshot())});
  }});
  await hooks.refresh(e);
  e.full.state.evidence.E1={id:'E1',command:'python check_result.py',executed:true,complete:true,clean:true,exitCode:0,after:e.full.state.scope,stdout:'Saved result.json checked: independent sum=6',stderr:''};
  return {e,events,requests,async stop(){await handlers.get('agent/turn-stopping')({agent,signal:controller.signal});},restore(){
    const saved=events.at(-1).snapshot;e.full=new FullTask(config,structuredClone(saved));delete e.cliCritic;
  }};
}

for(const cost of [false,true])test(`CLI settled schema failure is precisely repaired once through original meter, cost=${cost}`,async t=>{
  const f=await fixture(t,{cost});await f.stop();
  assert.equal(f.requests.length,2);assert.equal(f.e.full.state.usage.requests,2);assert.equal(f.e.full.state.usage.roles.critic,2);
  assert.equal(f.e.full.completion.state.status,'completed_publicly');
  assert.equal(f.requests[1].previous_review.protocol_invalid,true);
  assert.match(f.requests[1].previous_review.reason,/acceptance requires requirement-to-observation checks/);
  assert.deepEqual(f.requests[0].evidence,f.requests[1].evidence);
  assert.equal(Object.values(f.e.full.state.cliProtocolRepairs).reduce((a,b)=>a+b,0),1);
  if(cost){assert.equal(f.e.full.state.cost.attempts,2);assert.equal(f.e.full.state.cost.uncertainAttempts,0);assert.equal(f.e.full.state.cost.pendingUpperCny,0);}
});

for(const options of [
  {name:'unknown cost',cost:true,usage:null},
  {name:'unknown usage without cost policy',usage:null},
  {name:'invalid cache usage',cost:true,usage:{...knownUsage,cacheReadTokens:-1}},
  {name:'pending unrelated reservation',cost:true,pending:true},
  {name:'transport failure',cost:true,network:true},
  {name:'unparsed response',cost:true,raw:'not JSON'},
  {name:'cancelled signal',cost:true,abort:true},
  {name:'valid semantic rejection',cost:true,reply:()=>({complete:false,reason:'The evidence does not cover the boundary case.',evidence_ids:['E1'],checks:[],missing_steps:['Check the required boundary case.']})}
])test(`CLI ${options.name} never authorizes an automatic format repair`,async t=>{
  const f=await fixture(t,options);await f.stop();
  assert.equal(f.requests.length,1);assert.equal(f.e.full.state.usage.requests,1);
  assert.equal(f.events.filter(e=>e.event==='cli_critic_protocol_repair_started').length,0);
  assert.equal(f.e.full.completion.state.status,'repair_pending');
  assert.equal(f.e.full.state.termination,undefined);
  if(options.name==='unknown cost')assert.equal(f.e.full.state.cost.uncertainAttempts,1);
});

test('CLI a second malformed response keeps solving and cannot buy another repair after task restoration',async t=>{
  const f=await fixture(t,{cost:true,reply:()=>invalid});await f.stop();
  assert.equal(f.requests.length,2);assert.equal(f.e.full.completion.state.status,'repair_pending');
  assert.equal(f.e.full.state.termination,undefined);
  f.restore();await f.stop();await f.stop();
  assert.equal(f.requests.length,2);assert.equal(Object.keys(f.e.full.state.cliProtocolRepairs).length,1);
  assert.ok(f.events.some(e=>e.event==='completion_review_deferred'));
  // Even loss of the separate completion-defer marker cannot reset the durable
  // proof-specific repair allowance; a new primary review gets no extra retry.
  f.e.full.completion.state.lastReview=null;await f.stop();
  assert.equal(f.requests.length,3);assert.equal(f.events.filter(e=>e.event==='cli_critic_protocol_repair_started').length,1);
});

for(const initialRequests of [398,399,400])test(`CLI protocol repair respects the unchanged 400-request cap from ${initialRequests}`,async t=>{
  const f=await fixture(t,{cost:true,initialRequests});await f.stop();
  assert.equal(f.requests.length,400-initialRequests);assert.equal(f.e.full.state.usage.requests,400);
  assert.equal(f.e.full.state.cost?.attempts??0,400-initialRequests);
  assert.equal(f.events.filter(e=>e.event==='cli_critic_protocol_repair_started').length,initialRequests===398?1:0);
});
