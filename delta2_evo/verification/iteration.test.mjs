import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import os from 'node:os';
import {mkdtempDisposable,writeFile,truncate} from 'node:fs/promises';
import {fingerprint,reviewScope,editAdvice} from '../src/workspace.mjs';
import {preflightChecks} from '../src/review-policy.mjs';
import samples from './r3-redacted.json' with {type:'json'};
import {parseRoleOutput,askRole,CompletedFormatError} from '../src/roles.mjs';
import {readVerdict,probeSetupError,reviewRoute} from '../src/critic-control.mjs';
import {reviewConcern} from '../src/submission-review.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {beforeCommit,submissionIntent,checkerDetour} from '../src/appworld-review.mjs';

const [verdict]=samples.filter(x=>x.kind==='verdict');
const decision={decision:'revise',requirements:[],checks:[],gaps:[]};
const wire=JSON.stringify(decision);
test('AppWorld: a checker detour requires two failed edits after the advisory, with no intervening progress',()=>{
  const a={reason:'repair_check',nextEvidence:74};
  const state={submissionAdvisory:a,evidence:{E74:{id:'E74',tool:'edit',nativeToolError:true},
    E75:{id:'E75',tool:'read'},E76:{id:'E76',tool:'edit',nativeToolError:true}}};
  assert.deepEqual(checkerDetour(state),['E74','E76']);
  for(const change of [{reason:'repair_implementation'},{nextEvidence:75},{detourNoted:true}])
    assert.equal(checkerDetour({...state,submissionAdvisory:{...a,...change}}),null);
  for(const tool of ['edit','bash','write']){
    state.evidence.E75.tool=tool;
    assert.equal(checkerDetour(state),null);
  }
});
test('AppWorld: give specific guidance for all eight observed rejected edits and no hint on unrelated errors',()=>{
  const errors=[...Array(2).fill('old_string and new_string must differ'),'old_string must be a non-empty string',
    ...Array(4).fill('invalid justification: expected a non-empty sentence'),
    'sandbox escalation to "workspace-write" is not strictly wider than this call\'s current "danger-full-access" mode'];
  for(const [i,msg] of errors.entries()){
    assert.match(editAdvice('edit',msg),i<3?/old_string/:/Keep the current sandbox/);
    assert.equal(editAdvice('read',msg),null);
  }
  assert.equal(editAdvice('edit','permission denied'),null);
  assert.equal(editAdvice('edit',''),null);
});
test('SWE: large workspaces require fresh, matching snapshots only during isolated review',async()=>{
  await using tmp=await mkdtempDisposable(path.join(os.tmpdir(),'evo-large-'));
  const big=path.join(tmp.path,'artifact');
  await writeFile(big,'');
  await truncate(big,67108865);
  const unknown=await fingerprint(tmp.path);
  assert.match(unknown,/^unknown:/);
  assert.equal(await reviewScope(tmp.path,unknown,false),unknown);
  const scope=await reviewScope(tmp.path,unknown,true);
  assert.match(scope,/^sha256:/);
  assert.equal(await reviewScope(tmp.path,unknown,true),scope);
  await writeFile(path.join(tmp.path,'new.py'),'changed');
  assert.notEqual(await reviewScope(tmp.path,unknown,true),scope);
  assert.match(await fingerprint(tmp.path,{maxBytes:67108864},true),/^unknown:/);
});
test('SWE: a read-only rebuild is unavailable and a patched loader is not a valid public check',()=>{
  const probe={command_execution:'failed',execution_identity:{exact_command:true},observation_complete:true,
    stderr:'File "_pandas_editable_loader.py", line 309, in rebuild\nPermissionError: [Errno 13] Permission denied',
    command:{command:'python -B -c "import pandas"'}};
  assert.match(probeSetupError(probe,'example'),/writable rebuild/);
  assert.equal(probeSetupError({...probe,stderr:probe.stderr.replace('_editable_loader','_module')},'example'),null);
  const plan=command=>preflightChecks({checks:[{arguments:{command},requirement_quotes:['example'],stdout_contains:[],
    provenance:{author:'critic',kind:'public_spec',expected_rule:'example'}}]},{publicTask:'example'});
  assert.equal(plan(probe.command.command).ok,true);
  assert.equal(plan('python -B -c "loader.MesonpyMetaFinder.rebuild = lambda self: tree"').ok,false);
});
test('Dask: preserve the actual verdict, ignore only the inert trailing status object',()=>{
  let ignored=0;
  const v=parseRoleOutput(verdict.text,'critic',()=>ignored++);
  assert.equal(ignored,1);
  assert.equal(v.decision,'accept');
  assert.deepEqual(v.requirement_refs,['Q1','Q2','Q3','Q4','Q5']);
  assert.throws(()=>parseRoleOutput(verdict.text,'semantic_planner'));
  for(const tail of [wire,'{"status":"complete","remaining_work":["x"]}','{"status":"complete","remaining_work":[],"decision":"accept"}','{"status":"complete"'])
    assert.throws(()=>parseRoleOutput(wire+tail,'critic'));
});
test('one format repair uses the same observations, no additional tool action',async()=>{
  const entry={id:'test',full:{state:{roleSerial:0,route:{provider:'fixture',model:'fixture'}}}};
  const sessions=new Map(), events=[],inputs=[];
  const ctx={llm:{async *stream(req){
    inputs.push(req.messages);
    yield {type:'block-end',block:{type:'text',text:inputs.length===1?wire+wire:wire}};
    yield {type:'finish',reason:{kind:'stop'}};
  }}};
  const payload={stage:'verdict',actual_check_observations:[{evidence_id:'E1',exitCode:1}]};
  const v=await readVerdict({request:()=>askRole(ctx,entry,'critic','fixture',payload,null,()=>{},sessions),
    spare:()=>true,decode:x=>x,record:(n,x)=>events.push([n,x])});
  assert.deepEqual(v,decision);
  assert.deepEqual(inputs[0],inputs[1]);
  assert.equal(inputs.length,2);
  assert.equal(sessions.size,0);
  assert.equal(events[0][1].repeat_tools,false);
});
test('transport interruption, exhaustion or cancellation cannot trigger a role replay',async()=>{
  for(const [error,spare,abort,count] of [[Error('stream'),true,false,1],
    [new CompletedFormatError('bad'),false,false,1],[new CompletedFormatError('bad'),true,false,2],
    [Error('abort'),true,true,0]]){
    let calls=0;
    await assert.rejects(readVerdict({signal:abort?AbortSignal.abort():undefined,
      request:async()=>{calls++;throw error;},spare:()=>spare,record:()=>{}}));
    assert.equal(calls,count);
  }
});
test('Modin: separate a broken checker from a genuine contradiction and replan once',()=>{
  const [bad,good]=samples.filter(x=>x.kind==='check').map(x=>({...x,...x.fields,command:{command:x.cmd},
    execution_identity:{exact_command:true},requirement_quotes:['merge'],check_available:true}));
  assert.match(probeSetupError(bad,'merge'),/unverified symbol/);
  assert.equal(probeSetupError(bad,'export to_pandas'),null);
  assert.equal(probeSetupError(good,'merge'),null);
  assert.equal(probeSetupError({...bad,stderr:bad.stderr.replace('ImportError:', '  File "app.py", line 10\nImportError:')},'merge'),null);
  const counterexample={evidence_id:good.evidence_id,requirement_ref:'Q1',field:'stderr',quote:good.claim,reason:'observed discrepancy'};
  const concern=reviewConcern([good],{counterexample},[{id:'Q1',quote:'merge'}]);
  const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true});
  planner.state.active='A';planner.state.routes=[{id:'A'}];
  const state={evidence:{[good.evidence_id]:good}};
  assert.equal(reviewRoute(planner,state,concern,bad),false);
  assert.equal(reviewRoute(planner,state,concern,good),true);
  assert.equal(planner.state.pending.kind,'route_window');
  assert.equal(planner.state.pending.counterexample.observation,good.claim);
  assert.equal(reviewRoute(planner,state,concern,good),false);
});
test('AppWorld: three actual submission forms versus a read-only probe; support workspace scripts',async()=>{
  await using tmp=await mkdtempDisposable(path.join(os.tmpdir(),'precommit-'));
  for(const s of samples.filter(s=>s.kind==='commit')){
    assert.equal(await submissionIntent(tmp.path,{command:s.prefix+" <<'PY'\n"+s.code+"\nPY"}),s.submitted);
  }
  await writeFile(path.join(tmp.path,'commit.py'),'print(apis.supervisor.complete_task())');
  assert.equal(await submissionIntent(tmp.path,{command:'python /opt/experiment/client.py --file commit.py'}),true);
  for(const arg of ['--file ../commit.py','--read-only --file commit.py',"<<'PY'\n# apis.supervisor.complete_task()\nPY"])
    assert.equal(await submissionIntent(tmp.path,{command:'python /opt/experiment/client.py '+arg}),false);
});
test('AppWorld: a grounded mismatch can defer once; no repeated writes or speculative blocking',async()=>{
  const state={taskGoal:'match actual items',evidence:{E4:{id:'E4',executed:true,complete:true,exitCode:0,stdout:'two items'}}};
  let calls=0;
  const opts={state,world:{revision:3},ask:async()=>{calls++;return {decision:'inspect',field:'stdout',
    evidence_id:'E4',quote:'two items',risk:'counts only',next_step:'read back item identities'};},record:()=>{}};
  assert.equal((await beforeCommit(opts)).kind,'deny');
  assert.equal(await beforeCommit(opts),null);
  opts.world.revision++;
  assert.equal(await beforeCommit({...opts,ask:async()=>({...await opts.ask(),quote:'fabricated'})}),null);
  opts.world.submitted=true;
  assert.equal(await beforeCommit(opts),null);
  assert.equal(calls,2);
});
