import test from 'node:test';
import assert from 'node:assert/strict';
import {requirementCatalog,normalizeCritic} from '../src/public-contract.mjs';
import {deliveryPaths,progressView} from '../src/progress.mjs';
import {installFull} from '../src/full-integration.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

test('V7 repair gives plain TB2 requirements real stable references without replacing public text',()=>{
  const task='Recover the rows and save recovered.json.\n\nPreserve original ordering and validate all rows.';
  const catalog=requirementCatalog(task);
  assert.deepEqual(catalog.map(x=>x.quote),task.split('\n\n'));
  assert.equal(normalizeCritic({requirement_refs:['Q1','Q2']},catalog).requirements.length,2);
  assert.throws(()=>normalizeCritic({requirement_refs:['Q999']},catalog),/Unknown public requirement/);
  assert.deepEqual(requirementCatalog('# Requirements\n- Preserve ordering\n- Validate rows').map(x=>x.quote),['- Preserve ordering','- Validate rows']);
});

test('V7 repair tracks required trained artifacts and real remaining wall time without reducing limits',()=>{
  assert.deepEqual(deliveryPaths('Save the final model to /app/model.bin and save weights.pt.'),['model.bin','weights.pt']);
  const state={taskGoal:'Save model.bin.',usage:{requests:41,tools:33},startedAt:Date.now()-3600*1000};
  progressView(state,{maxRequests:400,maxTools:600,wallSeconds:7200},{'model.bin':'missing'});
  assert.deepEqual(state.delivery.missing,['model.bin']);
  assert.equal(state.budgetView.maxRequests,400);
  assert.ok(state.budgetView.remaining_seconds>=3598&&state.budgetView.remaining_seconds<=3600);
});

test('compaction repair stays in the shared request and cost meter, and retries only a known output truncation',async()=>{
 const handlers=new Map(),events=[],full=new FullTask({}),e={id:'meter-test',full,policy:new Policy()};
 const costPolicy={provider:'fixture',model:'fixture',priceBasis:'test fixed rates',limitCny:5,maxInputTokens:128000,maxOutputTokens:16384,inputPerMillion:2,outputPerMillion:8,cacheReadPerMillion:.04};
 installFull({on:(n,h)=>handlers.set(n,h),tools:{register(){}}},{input:{maxRequests:400,maxTools:600,costPolicy},root:'.',stateFor:()=>e,persist:(_e,event,data)=>events.push({event,...data}),entries:new Map([[e.id,e]])});
 const dispatch=async(finish,usage)=>{
   const options={sessionId:e.id,provider:'fixture',model:'fixture',purpose:'compaction',maxTokens:4096,messages:[{role:'user',content:[{type:'text',text:'Summarize task'}]}]};
   for await(const _ of handlers.get('llm/stream')(options,async function*(){if(usage)yield{type:'usage',usage};yield{type:'finish',reason:{kind:finish}};})){}
   return options;
 };
 const usage={inputTokens:100,outputTokens:4096,cacheReadTokens:20,cacheWriteTokens:0};
 assert.equal((await dispatch('max-tokens',usage)).maxTokens,4096);
 assert.equal(full.state.usage.requests,1);assert.equal(full.state.cost.attempts,1);
 assert.equal((await dispatch('stop',{...usage,outputTokens:300})).maxTokens,8192);
 assert.equal((await dispatch('stop',{...usage,outputTokens:200})).maxTokens,4096);
 assert.equal(full.state.usage.requests,3);assert.equal(full.state.usage.roles.compaction,3);
 assert.equal(full.state.usage.cacheReadTokens,60);
 assert.equal(events.filter(e=>e.event==='request_completed').at(-1).finish,'stop');
 // The same four usage fields settle the ledger and authorize truncation repair.
 assert.equal((await dispatch('max-tokens',{...usage,cacheReadTokens:-1})).maxTokens,4096);
 assert.equal(full.state.cost.uncertainAttempts,1);
 assert.equal((await dispatch('stop',{...usage,outputTokens:100})).maxTokens,4096);
 full.state.usage.requests=400;
 await assert.rejects(dispatch('stop',usage),/request budget exhausted/);
 assert.equal(full.state.cost.attempts,5);assert.equal(full.state.termination.reason,'request_limit');
});
