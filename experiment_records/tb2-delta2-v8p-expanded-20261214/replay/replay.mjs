// Offline probes only. The recorded commands, stdout and stderr are opaque data.
// Run with Node 24+ from any working directory. No model or tool is invoked.
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';
import {pendingWork} from '../../../delta2_harness_v8p/src/completion-progress.mjs';

const here = new URL('.', import.meta.url);
const traces=JSON.parse(readFileSync(new URL('traces.json',here)));
const digest = f=>createHash('sha256').update(readFileSync(f)).digest('hex');
const result = {type:'offline_pending_work_and_stop_callback',llmCalls:0,toolCalls:0,
  input:digest(new URL('traces.json',here)),sources:{},prefixes:{},callback:[],controls:[]};

const checkpoints = new Set(['completion_review_admission','completion_review_deferred','completion_advisory_unchanged']);
const sources = {};
const versions = ['delta2_harness_v8','delta2_harness_v8p'];
for (const v of versions) {
  sources[v]=new URL('../../../'+v+'/src/',here);
  const {workflowSourceIdentity}=await import(new URL('workflow-runtime.mjs',sources[v]));
  result.sources[v]={integration:digest(new URL('full-integration.mjs',sources[v])),
    sourceHash:workflowSourceIdentity().sourceHash};
}
result.sources[versions[1]].guard=digest(new URL('completion-progress.mjs',sources[versions[1]]));

function prefixes(arm) {
  // Evaluate each historical prefix independently of any hypothetical model reply.
  const state={evidence:{}}, samples=[];
  for (const item of traces[arm].events) {
    if(item.evidence)state.evidence[item.evidence.id]=structuredClone(item.evidence);
    if(!checkpoints.has(item.event))continue;
    const prior=structuredClone(state), wait=pendingWork(state,[]);
    assert.deepEqual(state.evidence,prior.evidence);
    if(wait) {
      assert.equal(wait.reason,'background_progress');
      assert.equal(wait.channel,'detached');
      assert.equal(pendingWork(structuredClone(state),[]),null,'duplicate wait for the same progress');
    }
    const latest=Object.keys(state.evidence).at(-1);
    samples.push({hostSeq:item.hostSeq,line:item.line,priorStatus:item.status,latest,
      event:item.event,usage:item.usage,wait,prior});
  }
  result.prefixes[arm]=samples.map(({prior,...sample})=>sample);
  return samples;
}
const altered=prefixes('challenger'), fixed=prefixes('incumbent');
const first=altered.find(r=>r.hostSeq===386), last=altered.find(r=>r.hostSeq===429);
assert.equal(first.priorStatus,'review_unverified');
assert.equal(last.priorStatus,'incomplete_review_stalled');
for(const [sample,ev,percent] of [[first,'E35',51.3],[last,'E38',71]]) {
  assert.equal(sample.wait.launch,'E26'); assert.equal(sample.wait.evidenceId,ev);
  assert.equal(sample.wait.percent,percent);
}
assert.match(last.prior.evidence.E39.stdout,/Candidate bytes: 0/);
assert.equal(altered.find(r=>r.latest==='E33').wait.grace,true);
assert.equal(fixed.find(r=>r.latest==='E32').wait?.launch,'E28');
const ready=fixed.filter(r=>['E42','E43'].includes(r.latest));
assert.equal(ready.length,3);
assert.ok(ready.every(r=>r.wait===null),'completed artifact should reach the original checks');

// Counterexamples are local mutations or subsets, not additional recorded runs.
function negative(name,edit) {
  const state=structuredClone(last.prior);
  edit(state,state.evidence);
  assert.equal(pendingWork(state,[]),null,name);
  result.controls.push(name);
}
negative('unbound launch',(_,e)=>delete e.E26);
negative('new log without a launch',(_,e)=>e.E38.command=e.E38.command.replace('.log','.other'));
negative('earlier log no longer advancing',(_,e)=>e.E38.stdout=e.E38.stdout.replaceAll(/71\.0%/gu,'10.0%'));
negative('completed progress',(_,e)=>e.E38.stdout=e.E38.stdout.replaceAll(/71\.0%/gu,'100.0%'));
negative('terminal failure',(_,e)=>e.E38.stdout+='\nJob failed\n');
negative('existing public check passed',(_,e)=>e.E39.checkStatus='public_check_passed');
negative('candidate no longer empty',(_,e)=>e.E39.stdout='Candidate bytes: 108575691\n');
negative('incomplete sample',(_,e)=>e.E38.complete=false);

// Verify the real event handler as well as the pure detector. The original workspace,
// DSH and budget meters are gone. Reconstruct only the documented recovery counter
// and the active route phase. The DSH message factory is an inert identity function.
delete process.env.KZ_APPWORLD;
registerHooks({resolve(specifier,context,next) {
  if(specifier==='@deepseek-ai/dsh-llm')return {url:'data:text/javascript,export const createUserMessage=x=>x',shortCircuit:true};
  return next(specifier,context);
}});
const modules={};
for(const v of versions) {
  const take=part=>import(new URL(part+'.mjs',sources[v]));
  const [{FullTask},{installFull},{completionProgress}]=await Promise.all([
    take('full-task'),take('full-integration'),take('review-stability')]);
  modules[v]={FullTask,installFull,completionProgress};
}

async function invoke(v,sample,control='normal') {
  const {FullTask,installFull,completionProgress}=modules[v];
  const input={maxRequests:400,maxTools:600,wallSeconds:7200,criticEnabled:true,
    monitorEnabled:false,semanticPlannerEnabled:true};
  const full=new FullTask(input), state=full.state;
  Object.assign(state,structuredClone(sample.prior));
  full.planner.state.phase='solving';
  full.completion.state.status='review_unverified';
  full.clock.state.steps=sample.usage.nativeActions;
  state.observed=full.clock.state.steps;
  state.evidenceNext=state.observed+1;
  state.taskGoal='Train a model and check the updated artifact.';
  Object.assign(state.usage,sample.usage);
  state.reviewRecovery={followups:3,replanned:sample===last,clock:35,
    progress:completionProgress({...state,subgoals:full.goals.state},full.completion)};
  if(control==='requests exhausted')state.usage.requests=input.maxRequests;
  if(control==='tools exhausted')state.usage.tools=input.maxTools;
  const usage=structuredClone(state.usage);
  const logs=[],messages=[],handlers={},agent={steer:x=>messages.push(x)};
  const ctx={tools:{register(){},execute(){throw Error('offline replay forbids tools');}},
    on(name,fn){handlers[name]=fn;}};
  const entry={agent,full};
  // Stop immediately when the normal checker would be admitted. Never invoke a role.
  const admission=Symbol('normal review');
  const record=(_,name,data)=>{
    logs.push({name,data});
    if(name==='completion_review_admission')throw admission;
  };
  installFull(ctx,{root:fileURLToPath(here),input,snapshot:{},persist:record,
    stateFor:()=>entry,entries:new Map(),refreshJobs:async()=>{}});
  const exception=new AbortController();
  if(control==='cancelled')exception.abort();
  if(control==='completed artifact')state.reviewRecovery.followups=0;
  try {
    await handlers['agent/turn-stopping']({agent,signal:exception.signal});
  } catch(error) {
    if(error!==admission || control!=='completed artifact')throw error;
  }
  assert.deepEqual(state.usage,usage);
  assert.equal(state.reviewRecovery.followups,control==='completed artifact'?0:3);
  const wait=logs.find(r=>r.name==='completion_wait_for_progress');
  const deferred=logs.find(r=>r.name==='completion_review_deferred');
  if(control!=='normal'){
    assert.equal(messages.length,0);assert.equal(wait,undefined);
    if(control==='completed artifact')assert.equal(logs.find(r=>r.name==='completion_review_admission')?.data.allowed,true);
  }else if(v===versions[0]){
    assert.equal(wait,undefined);
    assert.equal(deferred?.data.reason,'three_followups_without_target_or_requirement_progress');
    if(sample===last){
      assert.equal(deferred.data.status,'incomplete_review_stalled');assert.equal(messages.length,0);
    }else assert.ok(logs.some(r=>r.name==='completion_recovery_queued'));
  }else{
    assert.equal(messages.length,1);
    assert.equal(wait?.data.evidenceId,sample.wait.evidenceId);
    assert.equal(wait.data.officialSuccess,null);
    assert.equal(deferred,undefined);
  }
  result.callback.push({v,hostSeq:sample.hostSeq,control,messages:messages.length,
    evidenceId:wait?.data.evidenceId,logs:logs.map(x=>x.name),status:deferred?.data.status});
}
for(const sample of [first,last])for(const v of versions)await invoke(v,sample);
for(const sample of ready.filter(s=>s.event==='completion_review_admission'))await invoke(versions[1],sample,'completed artifact');
for(const control of ['cancelled','requests exhausted','tools exhausted'])await invoke(versions[1],last,control);
result.ok=true;
console.log(JSON.stringify(result,null,2));
