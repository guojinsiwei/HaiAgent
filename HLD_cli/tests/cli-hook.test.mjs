import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile,writeFile} from 'node:fs/promises';
import {spawnSync} from 'node:child_process';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {installFull} from '../src/full-integration.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';
import {compactRolePayload} from '../src/compact-roles.mjs';

test('real HLD stopping hook uses shared metering and current native evidence',async t=>{
 const root=await mkdtemp(path.join(tmpdir(),'hld-cli-hook-'));t.after(()=>rm(root,{recursive:true,force:true}));
 const prior=process.env.HLD_CLI_CRITIC;process.env.HLD_CLI_CRITIC='1';t.after(()=>{if(prior===undefined)delete process.env.HLD_CLI_CRITIC;else process.env.HLD_CLI_CRITIC=prior;});
 const handlers=new Map(),logs=[];let calls=0;
 const paid=process.env.HLD_PAID_HOOK==='1';
 const paidReceipt={status:'not_requested'};
 const response=async options=>{
   if(!paid)return {complete:true,reason:'public check passes',evidence_ids:['E1'],checks:[{requirement_ids:['Q1'],evidence_id:'E1',field:'stdout',quote:'matches independent sum([1,2,3])',reason:'Saved JSON parsed and compared with the original task arithmetic rule.'}],missing_steps:[]};
   const file=new URL('../verification/paid-hook.json',import.meta.url);
   paidReceipt.status='reserved';await writeFile(file,JSON.stringify(paidReceipt));
   const key=(await readFile(new URL('../../.runtime-secrets/taotoken-evolution-20261123.key',import.meta.url),'utf8')).trim();
   const reply=await fetch('https://api.taotoken.net/token/v1/messages',{method:'POST',headers:{'Content-Type':'application/json','x-api-key':key,'anthropic-version':'2023-06-01'},body:JSON.stringify({model:'deepseek-flash',temperature:0,max_tokens:2048,thinking:{type:'disabled'},system:options.system,messages:options.messages}),signal:AbortSignal.timeout(180000)});
   const data=await reply.json();Object.assign(paidReceipt,{status:data.usage?'settled':'unknown',http:reply.status,usage:data.usage,response:data.content});await writeFile(file,JSON.stringify(paidReceipt,null,2));
   assert.equal(reply.status,200);assert.equal(data.stop_reason,'end_turn');
   return JSON.parse(data.content.filter(x=>x.type==='text').map(x=>x.text).join(''));
 };
 const ctx={on(name,callback){handlers.set(name,callback);},tools:{register(){}},llm:{stream(options){
   return handlers.get('llm/stream')(options,async function*(){calls++;const value=await response(options);yield {type:'block-end',block:{type:'text',text:JSON.stringify(value)}};yield {type:'usage',usage:{inputTokens:paid?paidReceipt.usage.input_tokens:100,outputTokens:paid?paidReceipt.usage.output_tokens:40}};yield {type:'finish',reason:{kind:'stop'}};});
 }}};
 const full=new FullTask({criticEnabled:true,semanticPlannerEnabled:false}),policy=new Policy();
 full.state.taskGoal='Save result.json containing sum of [1,2,3], then verify its saved contents equal 6.';full.state.route={provider:'fixture',model:'fixture'};
 await writeFile(path.join(root,'result.json'),'{"sum":6}');
 const execution=spawnSync('python',['-c','import json; assert json.load(open("result.json"))["sum"] == sum([1,2,3]); print("Saved result.json parsed; sum=6; matches independent sum([1,2,3]).")'],{cwd:root,encoding:'utf8'});
 assert.equal(execution.status,0);
 const e={id:'fixture',full,policy};const agent={steer(){throw Error('valid evidence must be accepted');}};e.agent=agent;
 const hooks=installFull(ctx,{input:{maxRequests:400,maxTools:600},root,stateFor:()=>e,persist:(_e,event,data)=>logs.push({event,...data,snapshot:structuredClone(e.full.snapshot())}),entries:new Map([[e.id,e]])});
 await hooks.refresh(e);
 full.state.evidence.E1={id:'E1',command:'python -c public_assertion',after:full.state.scope,executed:true,complete:true,clean:true,exitCode:0,stdout:execution.stdout,stderr:execution.stderr};
 await handlers.get('agent/turn-stopping')({agent,signal:new AbortController().signal});
 assert.equal(full.completion.state.status,'completed_publicly');assert.equal(full.state.usage.requests,1);assert.equal(calls,1);
 const saved=logs.filter(r=>r.event==='cli_critic_review').at(-1).snapshot;
 assert.equal(saved.completion.status,'completed_publicly');assert.ok(saved.completion.lastReview);
 assert.ok(saved.cliCriticCache.entries.length);
 e.full=new FullTask({criticEnabled:true,semanticPlannerEnabled:false},JSON.parse(JSON.stringify(saved)));
 delete e.cliCritic; // Simulate recreating plugin/task state after the last durable commit.
 await handlers.get('agent/turn-stopping')({agent,signal:new AbortController().signal});
 assert.equal(calls,1);assert.equal(logs.filter(r=>r.event==='cli_critic_review').at(-1).cached,true);
});
test('short role payload drops duplicated narrative but preserves exact evidence',()=>{
 const evidence={E1:{stdout:'exact assertion'}};const p={task:'original',evidence,panel:{subgoals:['g'],structured:{long:'x'.repeat(50000)}}};
 const r=compactRolePayload('monitor',p);assert.deepEqual(r.evidence,evidence);assert.deepEqual(r.working_state.subgoals,['g']);assert.ok(JSON.stringify(r).length<1000);assert.equal(compactRolePayload('semantic_planner',p),p);
});
