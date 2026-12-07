// Offline fault injection and real local checks. No remote models or benchmarks.
import assert from 'node:assert/strict';
import {mkdtemp,mkdir,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {CliCritic,criticInput} from '../src/cli-critic.mjs';
import {installFull} from '../src/full-integration.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy} from '../src/policy.mjs';

let networkAttempts=0;
globalThis.fetch=async()=>{networkAttempts++;throw Error('Offline audit forbids network/model requests');};
process.env.HLD_PAID_HOOK='0';
process.env.HLD_CLI_CRITIC='1';
process.env.HLD_COMPACT_ROLES='1';
const out=new URL(process.argv.includes('--repaired')?'../verification/offline-repair-20261202/':'../verification/offline-audit-20261202/',import.meta.url);
await mkdir(out,{recursive:true});
const rows=[],metrics={};
async function check(name,run){
 try{const detail=await run();rows.push({name,passed:true,detail});}
 catch(error){rows.push({name,passed:false,error:error.message});}
 console.log(`${rows.at(-1).passed?'PASS':'FAIL'} ${name}${rows.at(-1).error?': '+rows.at(-1).error:''}`);
}
const accepted=()=>({complete:true,reason:'Saved contents match the public arithmetic rule.',evidence_ids:['E1'],missing_steps:[]});
const rejected=()=>({complete:false,reason:'More public checks required.',evidence_ids:[],missing_steps:['Check the remaining required output.']});
const input=()=>criticInput('Save result.json with sum([1,2,3])=6.','sha256:fixture',{E1:{id:'E1',after:'sha256:fixture',command:'node public-check.mjs',executed:true,complete:true,clean:true,exitCode:0,stdout:'Saved result.json verified: sum=6',stderr:''}});

await check('accept_current_substantive_receipt_and_cache',async()=>{
 const c=new CliCritic();let calls=0;const model=async()=>{calls++;return accepted();};
 assert.equal((await c.review(input(),model)).complete,true);
 assert.equal((await c.review(input(),model)).cached,true);assert.equal(calls,1);
});
await check('cache_rejects_unchanged_state_without_extra_model_calls',async()=>{
 const c=new CliCritic();let calls=0;const model=async()=>{calls++;return rejected();};
 await c.review(input(),model);assert.equal((await c.review(input(),model)).cached,true);assert.equal(calls,1);
});
await check('task_scope_and_evidence_changes_invalidate_cache',async()=>{
 for(const mutate of [p=>p.task+=' Require a second artifact.',p=>p.scope='sha256:changed',p=>p.evidence[0].stdout='Changed actual output']){
  const c=new CliCritic();let calls=0;const model=async()=>{calls++;return rejected();};
  await c.review(input(),model);const p=input();mutate(p);await c.review(p,model);assert.equal(calls,2);
 }
});
await check('unknown_fingerprint_families_cannot_establish_current_proof',async()=>{
 for(const scope of ['unknown','unknown:incomplete_workspace_observation','unknown:dynamic_command_state','']){
  const p=criticInput('Check current result',scope,{E1:{...input().evidence[0],after:scope}});
  assert.equal((await new CliCritic().review(p,async()=>accepted())).complete,false,`Accepted scope ${scope}`);
 }
});
await check('incomplete_failed_unclean_unexecuted_and_stale_receipts_rejected',async()=>{
 for(const change of [{complete:false},{exitCode:1},{clean:false},{executed:false},{current:false}]){
  const p=input();Object.assign(p.evidence[0],change);assert.equal((await new CliCritic().review(p,async()=>accepted())).complete,false);
 }
});
await check('fabricated_evidence_id_and_trivial_marker_rejected',async()=>{
 assert.equal((await new CliCritic().review(input(),async()=>({...accepted(),evidence_ids:['E999']}))).complete,false);
 for(const command of ['echo PASS','true','ls /app','pwd']){
  const p=input();p.evidence[0].command=command;assert.equal((await new CliCritic().review(p,async()=>accepted())).complete,false);
 }
});
await check('invalid_model_output_keeps_solver_continuation',async()=>{
 for(const model of [async()=>'{',async()=>{throw Error('response cut off');}]){
  const r=await new CliCritic().review(input(),model);assert.equal(r.complete,false);assert.ok(r.missing_steps.length);assert.ok(r.unavailable);
 }
});

async function fixture(response=()=>accepted(),compact=true){
 const base=await mkdtemp(path.join(tmpdir(),'hld-offline-acceptance-'));
 const root=path.join(base,'workspace'),rawDir=path.join(base,'audit');await mkdir(root);await mkdir(rawDir);
 await writeFile(path.join(root,'result.json'),'{"sum":6}');
 const handlers=new Map(),tools=new Map(),logs=[],steers=[],calls=[];
 const full=new FullTask({criticEnabled:true,semanticPlannerEnabled:false}),policy=new Policy();
 full.state.taskGoal='Save result.json containing the sum of [1,2,3], then verify saved sum equals 6.';
 full.state.route={provider:'offline-fixture',model:'offline-fixture',maxTokens:16384};
 const agent={steer:x=>steers.push(x)},e={id:'offline',full,policy,agent,rawDir};
 const ctx={on:(name,callback)=>handlers.set(name,callback),tools:{register:tool=>tools.set(tool.name,tool)},llm:{stream(options){
  return handlers.get('llm/stream')(options,async function*(){
   calls.push(options);const reply=await response(options);
   yield {type:'block-end',block:{type:'text',text:typeof reply==='string'?reply:JSON.stringify(reply)}};
   yield {type:'usage',usage:{inputTokens:100,outputTokens:40}};
   yield {type:'finish',reason:{kind:'stop'}};
  });
 }}};
 const hooks=installFull(ctx,{input:{maxRequests:400,maxTools:600},root,stateFor:()=>e,persist:(_e,event,data)=>logs.push({event,...data}),entries:new Map([[e.id,e]])});
 await hooks.refresh(e);
 const script='import fs from "node:fs";import assert from "node:assert/strict";assert.equal(JSON.parse(fs.readFileSync("result.json","utf8")).sum,[1,2,3].reduce((a,b)=>a+b,0));console.log("Saved result.json verified: sum=6")';
 await writeFile(path.join(root,'public-check.mjs'),script);await hooks.refresh(e);
 const execution=spawnSync(process.execPath,['public-check.mjs'],{cwd:root,encoding:'utf8'});assert.equal(execution.status,0);
 const args={command:'node public-check.mjs',description:'Verify the saved result by an independent arithmetic rule'};
 full.observe({name:'bash',callId:'real-local-check',arguments:args},{executed:true,complete:true,exitCode:execution.status,stdout:execution.stdout,stderr:execution.stderr},full.state.scope,full.state.scope,{}, {},policy,'local-execution');
 process.env.HLD_COMPACT_ROLES=compact?'1':'0';
 return {e,full,policy,root,rawDir,handlers,tools,logs,steers,calls,hooks,args,
  stop:()=>handlers.get('agent/turn-stopping')({agent,signal:new AbortController().signal}),
  dispose:()=>rm(base,{recursive:true,force:true})};
}
async function withFixture(fn,response,compact){const f=await fixture(response,compact);try{return await fn(f);}finally{await f.dispose();}}

await check('real_local_artifact_check_reaches_metered_completion_hook',()=>withFixture(async f=>{
 await f.stop();assert.equal(f.full.completion.state.status,'completed_publicly');assert.equal(f.full.state.usage.requests,1);
 assert.equal(f.calls[0].maxTokens,2048);assert.equal(f.full.state.usage.roles.critic,1);
 await f.stop();assert.equal(f.calls.length,1);
}));
await check('open_ledger_gap_blocks_model_acceptance',()=>withFixture(async f=>{
 f.full.state.taskGoal+=' Also save and validate second.json.';
 f.full.completion.upsert('requirement:second-output',{kind:'public_requirement_gap',detail:'The required second output has not been verified.'});
 await f.stop();assert.notEqual(f.full.completion.state.status,'completed_publicly',`Accepted with ${f.full.completion.open().length} open gap`);
}));
await check('pending_declared_subgoal_blocks_model_acceptance',()=>withFixture(async f=>{
 f.full.state.taskGoal+=' Also save and validate missing.json.';
 f.full.metadata({subgoal_plan:[{id:'G1',title:'Validate second artifact',acceptance:'All required artifacts are saved',targets:['missing.json'],depends_on:[]}]});
 await f.stop();assert.notEqual(f.full.completion.state.status,'completed_publicly',`Accepted with G1=${f.full.goals.state.items.G1.status}`);
}));
await check('rejection_after_workspace_change_clears_completed_status',()=>withFixture(async f=>{
 await f.stop();await writeFile(path.join(f.root,'result.json'),'{"sum":5}');await f.stop();
 assert.notEqual(f.full.completion.state.status,'completed_publicly','Old completed status retained after current evidence rejected');
}));
await check('same_invalid_review_does_not_repeat_model_call_ten_times',()=>withFixture(async f=>{
 for(let i=0;i<10;i++)await f.stop();
 metrics.invalidReviewLoop={model_fixture_calls:f.calls.length,steers:f.steers.length,usage_requests:f.full.state.usage.requests};
 assert.ok(f.calls.length<=2,`Same invalid state made ${f.calls.length} critic calls`);
},()=>'{broken-json'));
await check('same_rejected_completion_recovers_instead_of_ten_identical_nudges',()=>withFixture(async f=>{
 for(let i=0;i<10;i++)await f.stop();
 metrics.rejectedReviewLoop={model_fixture_calls:f.calls.length,steers:f.steers.length,review_recovery:f.full.state.reviewRecovery??null};
 assert.ok(f.full.state.reviewRecovery||f.logs.some(r=>r.event==='completion_recovery_queued'),'No completion recovery tracking after ten identical rejected stops');
},()=>rejected()));

await check('a_new_real_check_after_bad_protocol_allows_fresh_review',()=>withFixture(async f=>{
 await f.stop();
 await writeFile(path.join(f.root,'public-check.mjs'),(await readFile(path.join(f.root,'public-check.mjs'),'utf8'))+'\nconsole.log("Independent recheck of the persisted JSON completed.");\n');
 await f.hooks.refresh(f.e);
 const execution=spawnSync(process.execPath,['public-check.mjs'],{cwd:f.root,encoding:'utf8'});assert.equal(execution.status,0);
 // New measured output, rather than a renumbered copy of the same receipt.
 const observation={executed:true,complete:true,exitCode:0,stdout:execution.stdout,stderr:execution.stderr};
 f.full.observe({name:'bash',callId:'new-check',arguments:f.args},observation,f.full.state.scope,f.full.state.scope,{}, {},f.policy,'new-local-execution');
 await f.stop();assert.equal(f.calls.length,2);assert.equal(f.full.completion.state.status,'completed_publicly');
},options=>options.sessionId.endsWith(':1')?'{bad-json':({...accepted(),evidence_ids:['E2']})));
await check('pending_goal_can_be_verified_and_then_accepted',()=>withFixture(async f=>{
 f.full.metadata({subgoal_plan:[{id:'G1',title:'Verify saved sum',acceptance:'Saved sum equals 6',targets:['result.json'],depends_on:[],verification:{arguments:f.args,stdout_contains:['sum=6']}}]});
 await f.stop();assert.notEqual(f.full.completion.state.status,'completed_publicly');
 await f.hooks.refresh(f.e);const deps=f.full.state.dependencies;
 const r=spawnSync(process.execPath,['public-check.mjs'],{cwd:f.root,encoding:'utf8'});assert.equal(r.status,0);
 f.full.observe({name:'bash',callId:'goal-check',arguments:f.args},{executed:true,complete:true,exitCode:0,stdout:r.stdout,stderr:r.stderr},f.full.state.scope,f.full.state.scope,deps,deps,f.policy,'goal-local-execution');
 assert.equal(f.full.goals.state.items.G1.status,'check_passed');
 await f.stop();assert.equal(f.full.completion.state.status,'completed_publicly');
},()=>({...accepted(),evidence_ids:['E1']})));
await check('repeated_final_claim_queues_semantic_route_and_keeps_solving',()=>withFixture(async f=>{
 // A live semantic route has already passed its initial reconnaissance.
 f.full.planner.enabled=true;f.full.planner.state.phase='solving';
 await f.stop();await f.stop();
 assert.equal(f.full.planner.state.pending?.kind,'completion_review_stalled');
 assert.equal(f.calls.length,1);assert.equal(f.steers.length,2);
 assert.equal(f.full.completion.state.status,'repair_pending');
 assert.ok(f.logs.some(x=>x.event==='completion_recovery_queued'&&x.semantic===true));
},()=>rejected()));

function fillContext(full){
 full.context.state.facts=Array.from({length:25},(_,i)=>({text:`Retained public fact ${i}: `+'context '.repeat(70),evidence_ids:['E1']}));
 full.context.state.unresolved_issues=Array.from({length:15},(_,i)=>({text:`Unresolved requirement ${i}: `+'condition '.repeat(40),evidence_ids:['E1']}));
}
await check('compact_solver_panel_preserves_retained_context_and_history_reader',()=>withFixture(async f=>{
 fillContext(f.full);const before=JSON.stringify(f.full.context.state);
 process.env.HLD_COMPACT_ROLES='0';const normal=f.full.panel(f.policy);
 process.env.HLD_COMPACT_ROLES='1';const compact=f.full.panel(f.policy);
 assert.equal(JSON.stringify(f.full.context.state),before);assert.ok(compact.text.length<=8000);assert.ok(compact.text.length<normal.text.length);
 const context=await f.tools.get('kz_history').execute({id:'context'},{agent:f.e.agent,signal:new AbortController().signal});
 let text=context.text,offset=context.next_offset;
 while(offset!==null){const next=await f.tools.get('kz_history').execute({id:'context',offset},{agent:f.e.agent,signal:new AbortController().signal});text+=next.text;offset=next.next_offset;}
 assert.equal(JSON.parse(text).structured.unresolved_issues.length,15);
 metrics.solverPanel={normal_chars:normal.text.length,compact_chars:compact.text.length,retained_unresolved_issues:15,history_chars:text.length};
}));
async function monitorRequest(compact){return withFixture(async f=>{
 fillContext(f.full);f.full.state.observed=24;f.full.state.pendingEvidence=['E1'];
 await f.hooks.beforeStep({agent:f.e.agent,messages:[],signal:new AbortController().signal});
 const request=f.calls.find(r=>r.sessionId.includes(':monitor:'));assert.ok(request,'Monitor did not run');
 return JSON.parse(request.messages[0].content[0].text);
},()=>({verdict:'progress',reason:'Saved output has current public evidence.',evidence_ids:['E1'],memories:[]}),compact);}
await check('real_monitor_request_is_reduced_by_new_compaction',async()=>{
 const normal=await monitorRequest(false),compact=await monitorRequest(true);
 metrics.monitor={normal_chars:JSON.stringify(normal).length,compact_chars:JSON.stringify(compact).length,identical:JSON.stringify(normal)===JSON.stringify(compact)};
 assert.ok(metrics.monitor.compact_chars<metrics.monitor.normal_chars,'Real Monitor request is unchanged by new compaction');
});
async function advisorRequest(compact){return withFixture(async f=>{
 fillContext(f.full);
 f.full.state.evidence.E1.failureObserved=true;f.full.state.evidence.E1.exitCode=1;f.full.state.evidence.E1.clean=false;
 f.full.state.evidence.E1.stdout='Exact public check mismatch: expected 6, observed 5.';
 await f.tools.get('kz_consult').execute({question:'Which arithmetic premise should be checked?'},{agent:f.e.agent,signal:new AbortController().signal});
 const request=f.calls.find(r=>r.sessionId.includes(':advisor:'));assert.ok(request);
 return JSON.parse(request.messages[0].content[0].text);
},()=>({alternatives:[{hypothesis:'The saved value may be wrong.',evidence_ids:['E1'],check:'Read and independently recompute the saved sum.',difference:'Distinguish wrong calculation from wrong serialization.'}]}),compact);}
await check('real_advisor_request_is_shorter_and_retains_trigger_receipt',async()=>{
 const normal=await advisorRequest(false),compact=await advisorRequest(true);
 metrics.advisor={normal_chars:JSON.stringify(normal).length,compact_chars:JSON.stringify(compact).length};
 assert.ok(metrics.advisor.compact_chars<metrics.advisor.normal_chars);
 assert.deepEqual(compact.handover.failed_attempts_and_trigger_evidence,normal.handover.failed_attempts_and_trigger_evidence);
 assert.equal(compact.task,normal.task);
});

assert.equal(networkAttempts,0);
const sourceHashes={};
for(const name of ['cli-critic.mjs','compact-roles.mjs','full-integration.mjs','full-task.mjs','cli-plugin.mjs','roles.mjs']){
 sourceHashes[name]=createHash('sha256').update(await readFile(new URL('../src/'+name,import.meta.url))).digest('hex');
}
const result={date:new Date().toISOString(),node:process.version,remote_model_calls:0,network_attempts:networkAttempts,
 method:'Deterministic model fault injection, real local child-process checks, actual HLD completion/role hooks; measures control behavior, not model semantic accuracy.',
 counts:{total:rows.length,passed:rows.filter(r=>r.passed).length,failed:rows.filter(r=>!r.passed).length},sourceHashes,metrics,rows};
await writeFile(new URL('acceptance.json',out),JSON.stringify(result,null,2));
console.log(JSON.stringify({counts:result.counts,metrics},null,2));
process.exitCode=result.counts.failed?1:0;
