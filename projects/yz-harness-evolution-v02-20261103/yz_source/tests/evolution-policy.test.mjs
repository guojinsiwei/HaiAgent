import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {validateEvolutionPolicy, policyHash} from '../src/evolution-policy.mjs';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import {freezeCuts, replay, propose, sourceLock, hash, read, write} from '../../evolution.mjs';

process.env.HLD_PLANNER_PROTOCOL = '2';
const png = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const policy = {schema_version:1,kind:'defer_productive_route_review',max_deferrals:1,scope:{benchmarks:['osworld']}};
const options = {taskId:'evolution',instruction:'Inspect the document',adaptiveRecovery:true,routeWindow:2};

function act(c) {
  c.propose({actions:[`pyautogui.click(${c.state.step + 1}, 1)`],description:'Inspect next item'});
  c.observe({base64:png,receipt:{status:'success',publicMessage:'GUI executor acknowledged action'}});
}
function monitor(c) {
  const eid = c.state.recent.at(-1);
  c.context('monitor');
  c.apply('monitor',{verdict:'progress',reason:'Next item is visible',evidence_ids:[eid],memories:[],
    latest_action:{evidence_id:eid,outcome:'effective',reason:'Expected item is visible'}});
}
function plan(c, initial=false) {
  c.context('planner');
  c.apply('planner',initial ? {
    task_model:{problem:'Inspect document',environment:'viewer',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use viewer',mechanism:'Navigate items',target:'document',
      steps:['open item','read item'],progress_signal:'item visible',abandon_when:'viewer fails',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'viewer available',evidence_ids:[]}],
    reason:'Use viewer',evidence_ids:[]
  } : {new_routes:[],evaluations:[{route_id:'D1',suitability:.8,disposition:'retain',reason:'Continue viewing',evidence_ids:[]}],
    reason:'Continue viewing',evidence_ids:[]});
}
function fixture() {
  const c = new SUZController(options);
  c.observe({base64:png});
  c.state.contractReady = true; // This test fixture supplies an already accepted task contract.
  plan(c,true);act(c);act(c);monitor(c);
  c.planner.queue('route_window',['E1','E2']);
  assert.equal(c.schedule().plan,true);
  return c;
}
function candidate(mutator=()=>{},mode='enforce') {
  const source=fixture();
  const c = new SUZController({...options,evolutionPolicy:policy,evolutionMode:mode,benchmark:'osworld',state:source.snapshot()});
  c.restoreFrames(source.state.frames.map(frame=>({...frame,base64:png})));
  mutator(c);
  return c;
}
const lastDecision = c => c.state.events.filter(e=>e.type==='evolution_schedule_decision').at(-1);

test('strict policy grammar and canonical scope hashes',()=>{
  assert.equal(validateEvolutionPolicy(null),null);
  for (const value of [{...policy,extra:true},{...policy,max_deferrals:2},{...policy,schema_version:'1'},
    {...policy,scope:{benchmarks:[]}},{...policy,scope:{benchmarks:['osworld','osworld']}},
    {...policy,scope:{benchmarks:['osworld'],other:true}},{...policy,kind:'remove_critic'}])
    assert.throws(()=>validateEvolutionPolicy(value),/evolution policy/);
  assert.equal(policyHash({...policy,scope:{benchmarks:['osworld','androidworld']}}),
    policyHash({...policy,scope:{benchmarks:['androidworld','osworld']}}));
});

test('no policy leaves baseline schedule and checkpoint untouched',()=>{
  const c=fixture(),before=c.snapshot(),a=c.schedule(),b=c.schedule();
  assert.deepEqual(a,b);assert.deepEqual(c.snapshot(),before);
  assert.equal(c.state.harnessEvolution,undefined);
});

test('enforced productive route defers only Planner and logs exact baseline',()=>{
  const c=candidate(),out=c.schedule(),decision=lastDecision(c);
  assert.equal(out.plan,false);assert.equal(decision.baseline_schedule.plan,true);
  assert.deepEqual(out,{...decision.baseline_schedule,plan:false});
  assert.equal(decision.evidence_id,'E2');assert.equal(decision.changed,true);
  assert.equal(decision.reason,'current_monitor_supports_productive_route');
});

test('shadow exercises the guard but preserves every role flag',()=>{
  const c=candidate(()=>{},'shadow'),out=c.schedule(),decision=lastDecision(c);
  assert.deepEqual(out,decision.baseline_schedule);
  assert.equal(decision.would_defer,true);assert.equal(decision.changed,false);
});

test('same-frame schedule is idempotent; a new observation cannot extend deferral',()=>{
  const c=candidate(),first=c.schedule(),before=c.snapshot();
  for(let i=0;i<10;i++)assert.deepEqual(c.schedule(),first);
  assert.deepEqual(c.snapshot(),before);
  act(c);monitor(c);
  assert.equal(c.schedule().plan,true);
  assert.equal(lastDecision(c).reason,'deferral_consumed_until_planner_applies');
  plan(c);
  assert.equal(c.state.harnessEvolution.must_plan,false);
});

test('same-frame changed obligations invalidate the earlier deferral',()=>{
  const c=candidate();assert.equal(c.schedule().plan,false);
  c.state.obligations.push({id:'G1',quote:'document',predicate:'Verify document identity'});
  assert.equal(c.schedule().plan,true);
  assert.equal(lastDecision(c).reason,'deferral_consumed_until_planner_applies');
});

test('unknown, failed, missing or inconsistent execution receipts fail closed',()=>{
  for (const status of ['unknown','failure',undefined]) {
    const c=candidate(c=>{c.state.evidence.E2.receipt_status=status;c.state.transitions.at(-1).receipt.status=status;});
    assert.equal(c.schedule().plan,true);assert.equal(lastDecision(c).reason,'execution_unconfirmed');
  }
  const c=candidate(c=>{c.state.transitions.at(-1).receipt.status='unknown';});
  assert.equal(c.schedule().plan,true);
});

test('fresh production Monitor judgment and correctly linked route evidence are required',()=>{
  for(const mutate of [c=>c.state.lastMonitor--,c=>c.state.feedback.at(-1).step--,
    c=>c.state.feedback.at(-1).verdict='uncertain',c=>c.state.feedback.at(-1).latest_action.outcome='uncertain',
    c=>c.state.feedback.at(-1).latest_action.evidence_id='E1',c=>c.state.feedback.at(-1).evidence_ids=['E1'],
    c=>c.state.evidence.E2.semanticRoute='D2',c=>c.state.evidence.E2.frame_ids=['F0','F1'],
    c=>c.state.transitions.at(-1).after='F1',c=>c.state.evidence.E2.executed=false]) {
    const c=candidate(mutate);assert.equal(c.schedule().plan,true);
    assert.equal(lastDecision(c).would_defer,false);
  }
});

test('anomaly triggers, outstanding issues and completion cannot be suppressed',()=>{
  for(const mutate of [c=>c.planner.state.pending.kind='visual_monitor_stalled',
    c=>c.state.activeRoleErrors.planner={reason:'bad protocol'},c=>c.state.goalIssues.G0={status:'contradicted'},
    c=>c.state.recoveryItems.push({status:'pending'}),c=>c.state.loopCandidate={step:c.state.step},
    c=>c.state.completionCandidate={text:'done'},c=>c.state.proposedAnswer={status:'SUCCESS'},
    c=>c.state.completionAudit={decision:'supported'},c=>c.state.contractReady=false,
    c=>c.controls={needsPlan:()=>true,state:{},snapshot:()=>({})},
    c=>c.routeExecution={pending:()=>false,needsReview:()=>true,active:()=>null,snapshot:()=>({})}]) {
    const c=candidate();mutate(c);assert.equal(c.schedule().plan,true);
    assert.equal(lastDecision(c).would_defer,false);
  }
});

test('verification and mismatched benchmark preserve native scheduling',()=>{
  const c=candidate();c.verification.state.phase='verifying';
  assert.equal(c.schedule().plan,true); // activeVerification is off in this fixture.
  assert.equal(lastDecision(c).reason,'verification_active');
  const d=candidate();d.evolution.benchmark='androidworld';
  assert.equal(d.schedule().plan,true);assert.equal(lastDecision(d).reason,'outside_scope');
});

test('restore retains one-frame budget and rejects policy/mode/scope removal',()=>{
  const c=candidate();c.schedule();const saved=c.snapshot();
  const d=new SUZController({...options,evolutionPolicy:policy,evolutionMode:'enforce',benchmark:'osworld',state:structuredClone(saved)});
  d.restoreFrames(c.state.frames.map(frame=>({...frame,base64:png})));
  assert.equal(d.schedule().plan,false);
  act(d);monitor(d);assert.equal(d.schedule().plan,true);
  for(const override of [{evolutionPolicy:null},{evolutionMode:'shadow'},{benchmark:'androidworld'},
    {evolutionPolicy:{...policy,scope:{benchmarks:['osworld','androidworld']}}}])
    assert.throws(()=>new SUZController({...options,evolutionPolicy:policy,evolutionMode:'enforce',benchmark:'osworld',
      ...override,state:structuredClone(saved)}),/checkpoint/);
});

function startRPC(t) {
  const runtime=fileURLToPath(new URL('..',import.meta.url));
  const folder=fs.mkdtempSync(path.join(os.tmpdir(),'yz-cut-test-'));
  const child=spawn(process.execPath,[path.join(runtime,'src/rpc.mjs')],{stdio:['pipe','pipe','pipe']});
  const requests=new Map();let serial=0;
  const reader=createInterface({input:child.stdout});
  child.stderr.resume();
  reader.on('line',line=>{
    const value=JSON.parse(line),entry=requests.get(value.request_id);
    if(entry){clearTimeout(entry.timer);requests.delete(value.request_id);entry.resolve(value);}
  });
  child.on('exit',code=>{
    for(const entry of requests.values()){clearTimeout(entry.timer);entry.reject(Error(`RPC exited ${code}`));}
    requests.clear();
  });
  const call=(op,args={})=>new Promise((resolve,reject)=>{
    const request_id=++serial,timer=setTimeout(()=>{requests.delete(request_id);reject(Error(`RPC timeout ${op}`));},10000);
    requests.set(request_id,{resolve,reject,timer});child.stdin.write(JSON.stringify({request_id,op,...args})+'\n');
  });
  const ok=async(op,args)=>{const value=await call(op,args);assert.equal(value.ok,true,value.error);return value.result;};
  t.after(async()=>{
    const closed=new Promise(resolve=>child.exitCode!==null?resolve():child.once('exit',resolve));
    reader.close();child.kill();await closed;
    for(const entry of requests.values())clearTimeout(entry.timer);
    fs.rmSync(folder,{recursive:true,force:true});
  });
  return {folder,runtime,call,ok};
}

test('RPC capture freezes exact pre-overlay state and replays both unused and consumed deferral budgets',async t=>{
  // This is a synthetic mechanism test: one-pixel images and injected role replies.
  // All copied cuts are explicitly relabelled synthetic before freezing; no test
  // artifact can serve as real model evidence for promotion.
  const {folder,runtime,ok}=startRPC(t),source=sourceLock(runtime).sha256;
  const config={...options,taskId:'synthetic-rpc-capture',routeWindow:1,benchmark:'osworld',
    evolutionPolicy:policy,evolutionMode:'shadow'};
  await ok('init',{directory:path.join(folder,'run'),config,capture_evolution_cuts:true,evolution_source_sha256:source});
  await ok('observe',{value:{base64:png}});
  await ok('context',{role:'critic',stage:'plan'});
  await ok('apply',{role:'critic',stage:'plan',value:{obligations:[{id:'G1',quote:'document',predicate:'Document inspected'}]}});
  await ok('context',{role:'planner'});
  await ok('apply',{role:'planner',value:{task_model:{problem:'Inspect document',environment:'viewer',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use viewer',mechanism:'Navigate items',target:'document',
      steps:['open item','read item'],progress_signal:'item visible',abandon_when:'viewer fails',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'viewer available',evidence_ids:[]}],
    reason:'Use viewer',evidence_ids:[]}});
  for(let step=1;step<=2;step++){
    await ok('propose',{value:{actions:[`pyautogui.click(${step}, 1)`],description:'Inspect next item'}});
    await ok('observe',{value:{base64:png,receipt:{status:'success',publicMessage:'Injected test executor receipt'}}});
  }
  await ok('context',{role:'monitor'});
  await ok('apply',{role:'monitor',value:{verdict:'progress',reason:'Injected visible next item',evidence_ids:['E2'],memories:[],
    latest_action:{evidence_id:'E2',outcome:'effective',reason:'Injected expected item visible'}}});
  const after=await ok('snapshot');assert.equal(after.harnessEvolution.must_plan,true);
  await ok('schedule'); // Captures the already consumed same-frame state too.
  const directory=path.join(folder,'run','schedule-cuts');
  const captured=fs.readdirSync(directory).sort().map(name=>read(path.join(directory,name)));
  const relevant=captured.filter(cut=>cut.state.lastMonitor===2&&cut.baseline_schedule.plan);
  assert.ok(relevant.some(cut=>cut.state.harnessEvolution.must_plan===false));
  assert.ok(relevant.some(cut=>cut.state.harnessEvolution.must_plan===true));
  for(const cut of relevant){
    assert.equal(cut.runtime_source_sha256,source);
    for(const frame of cut.state.frames)
      assert.equal(hash(fs.readFileSync(path.join(folder,'run','frames',frame.id+'.png'))),frame.sha256);
  }
  const selected=[relevant.find(c=>!c.state.harnessEvolution.must_plan),relevant.find(c=>c.state.harnessEvolution.must_plan)];
  const inputList=selected.map((cut,i)=>{
    const file=path.join(folder,`synthetic-cut-${i}.json`);
    write(file,{...cut,synthetic:true,fixture_only:true,fixture_note:'Injected role replies and generated one-pixel screenshot; zero model calls'});
    return {path:file,label:'normal',split:'development'};
  });
  const frozen=path.join(folder,'frozen');freezeCuts(inputList,frozen);
  const candidate=propose({attempts:[{task_id:'synthetic-discovery',source_sha256:hash('fixture'),benchmark:'osworld',
    periodic_reviews:1,same_step_progress:1,explicit_success_receipts:1}]},source)[0];
  const result=replay(path.join(frozen,'manifest.json'),candidate,runtime);
  assert.equal(result.passed,true);assert.equal(result.promotable,false);assert.equal(result.model_calls,0);
  assert.ok(result.rows.every(row=>row.synthetic&&row.changed&&row.status==='needs_interaction'));
  assert.ok(result.rows.every(row=>row.actual.plan===false&&row.baseline.plan===true));
});

test('RPC capture rejects a falsely supplied runtime source hash',async t=>{
  const {folder,call}=startRPC(t);
  const result=await call('init',{directory:path.join(folder,'run'),capture_evolution_cuts:true,
    evolution_source_sha256:'0'.repeat(64),config:{...options,evolutionPolicy:policy,benchmark:'osworld'}});
  assert.equal(result.ok,false);assert.equal(result.fatal,true);
  assert.match(result.error,/runtime source drift/);
});
