import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Controller, parseRole, actionKey, probeKey } from '../src/core.mjs';
import { defaultPolicy } from '../src/policy.mjs';

async function fixture(t,respond,policy=defaultPolicy()){
  const directory=await mkdtemp(join(tmpdir(),'thld-control-'));t.after(()=>rm(directory,{recursive:true,force:true}));
  const calls=[];let plans=0;let c;
  c=new Controller({task:'Implement exact portfolio risk and verify all public requirements.',directory,policy,complete:async req=>{
    calls.push(req);const p=JSON.parse(req.prompt);
    if(respond)return respond(req,p,c,calls);
    if(req.role==='monitor')return JSON.stringify({replan:true,reason:'Repeated measurement provides no improved task check.',progress:[]});
    if(req.role==='critic')return JSON.stringify({complete:true,reason:'Verification passed.',evidence:[c.evidence.at(-1).id]});
    const next=++plans;
    return JSON.stringify({route:['Implement the baseline faithfully.','Use stable accumulation with a verified library.','Change the matrix multiplication ordering.'][next-1]??`Alternative mechanism ${next}`,checks:['Public accuracy tests pass.'],...(p.currentRoute?{change:{dimension:'mechanism',before:p.currentRoute.route,after:'mechanism '+next,reason:'The repeated evidence refutes the active route.',evidence:[c.evidence.at(-1).id]}}:{})});
  }});
  const observe=(command,text='ok',exitCode=0)=>c.observe({id:String(c.observationCount),tool:'bash',args:{command},text,exitCode});
  return {c,calls,observe,directory};
}

test('planner accepts harmless fields and fenced JSON without double candidate protocol',()=>{
  const result=parseRole('planner','```json\n'+JSON.stringify({route:'Use the baseline.',checks:['Tests pass.'],candidates:[],notes:'extra'})+'\n```',new Set(),null,'initial');
  assert.deepEqual(result,{route:'Use the baseline.',checks:['Tests pass.']});
  assert.throws(()=>parseRole('critic',JSON.stringify({complete:true,reason:'done',evidence:['fake']}),new Set(),null,'finish'),/evidence/);
});

test('invalid initial planner falls back to the original task without stopping solver',async t=>{
  const {c,calls}=await fixture(t,()=>'{malformed');
  assert.match(await c.beforeStep(),/original requirements/);
  assert.equal(calls.length,2);assert.equal(c.status.protocolErrors,2);
  await c.beforeStep();assert.equal(calls.length,2);assert.equal(c.status.state,'running');
});

test('one bounded protocol correction may succeed and does not poison submission',async t=>{
  const {c,calls,observe}=await fixture(t,(req,p,c,calls)=>{
    if(calls.length===1)return '{}';
    if(req.role==='planner')return JSON.stringify({route:'Implement the verified library.',checks:['Tests pass.']});
    return JSON.stringify({complete:true,reason:'The task check passed.',evidence:[c.evidence.at(-1).id]});
  });
  await c.beforeStep();await observe('pytest -q','3 passed',0);
  assert.equal(await c.beforeFinish(),null);assert.equal(c.status.state,'submitted');assert.equal(c.status.officialSuccess,null);assert.equal(calls.length,3);
});

test('known-settled truncation is repaired once; unknown transport is never retried',async t=>{
  const a=await fixture(t,(req,p,c,calls)=>{
    if(calls.length===1)throw Object.assign(new Error('Settled max-tokens'),{code:'THLD_PROTOCOL'});
    return JSON.stringify({route:'Use the library.',checks:['Tests pass.']});
  });
  await a.c.beforeStep();assert.equal(a.calls.length,2);assert.equal(a.c.status.protocolErrors,1);
  const b=await fixture(t,()=>{throw new Error('Unknown provider usage');});
  await assert.rejects(b.c.beforeStep(),/Unknown provider usage/);assert.equal(b.calls.length,1);
});

test('historical 127-command pattern gets guidance while every requested check remains available',async t=>{
  const {c,observe,directory}=await fixture(t);await c.beforeStep();
  for(let i=0;i<3;i++){assert.equal(c.admit('bash',{command:'python measure.py'}),null);await observe('python measure.py',`runtime: ${i+1}.1 ms`);await c.beforeStep();}
  for(let i=3;i<127;i++){
    assert.equal(c.admit('bash',{command:'python measure.py'}),null);
    await observe('python measure.py',`runtime: ${i+1}.1 ms`);await c.beforeStep();
  }
  const ev=(await readFile(join(directory,'events.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
  assert.ok(ev.some(x=>x.type==='route_switched'));assert.equal(c.observationCount,127);assert.equal(c.status.state,'running');
});

test('numeric and whitespace probe variants converge while edits keep exact identity',async t=>{
  assert.equal(probeKey('bash',{command:'python benchmark.py --size 5000'}),probeKey('bash',{command:'python  benchmark.py --size 8000'}));
  assert.notEqual(actionKey('bash',{command:'echo 1 > model.py'}),actionKey('bash',{command:'echo 2 > model.py'}));
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=0;i<3;i++){await observe(`python benchmark.py --size ${5000+i}`,`runtime: ${i+2} ms`);await c.beforeStep();}
  assert.equal(c.admit('bash',{command:'python benchmark.py --size 9000'}),null);
});

test('successful implementation edit does not manufacture progress and tests stay available',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=0;i<3;i++)await observe('python benchmark.py','runtime: 5 ms');
  assert.equal(c.admit('bash',{command:'python benchmark.py'}),null);
  await observe('echo implementation > output.py','',0);
  assert.equal(c.admit('bash',{command:'python benchmark.py'}),null);
  assert.equal(c.lastProgressAt,0);
});

test('unrecognized custom checks and many alternative routes never trigger no-progress termination',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=0;i<100;i++){
    await observe(`inspect_symbol_${String.fromCharCode(65+i)}`,'a new observation');
    await c.beforeStep();
  }
  assert.equal(c.status.state,'running');assert.equal(c.observationCount,100);assert.ok(c.routeSerial>=3);
});

test('changing timings and arbitrary echoed pass strings cannot pass budget review',async t=>{
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Profile the task.',checks:['Tests pass.']}):JSON.stringify({replan:false,reason:'Timing changed.',progress:[c.evidence.at(-1).id]}));
  await c.beforeStep();await observe('echo "3 passed"','3 passed');
  await c.beforeStep({budgetCheckpoint:true});assert.equal(c.status.state,'running');assert.equal(c.lastProgressAt,0);
});

test('printed runner names and appended output cannot mint test progress',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(const cmd of ["echo 'pytest'; printf '1 passed\\n'",'echo pytest','pytest -q; echo "10 passed"','python eval.py']){
    await observe(cmd,'1 failed',1);await observe(cmd,'10 passed',0);
  }
  assert.equal(c.lastProgressAt,0);assert.equal(c.progressIds.size,0);
  await observe('cd /app && python3 -m pytest -q 2>/dev/null','2 passed',0);
  assert.ok(c.lastProgressAt>0);
});

test('stderr redirection is diagnostic, with no effect on admission or progress',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=0;i<3;i++)await observe('python benchmark.py','runtime: 5 ms');
  assert.equal(c.admit('bash',{command:'python benchmark.py'}),null);
  await observe('python benchmark.py 2>/dev/null','runtime: 6 ms');
  assert.equal(c.admit('bash',{command:'python benchmark.py'}),null);
  assert.equal(c.mutations.size,0);
});

test('actual successful check improvement retains a productive route and permits checkpoint',async t=>{
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Fix the baseline.',checks:['Tests pass.']}):JSON.stringify({replan:false,reason:'The verification improved.',progress:[c.evidence.at(-1).id]}));
  await c.beforeStep();await observe('pytest -q','1 failed',1);await observe('pytest -q','1 passed',0);
  await c.beforeStep({budgetCheckpoint:true});assert.equal(c.status.state,'running');assert.equal(c.routeSerial,1);assert.equal(c.lastProgressAt,2);
});

test('oscillating test results do not mint progress beyond the historical best',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  await observe('pytest -q','2 passed',0);const best=c.lastProgressAt;
  for(let i=0;i<4;i++){await observe('pytest -q','1 passed, 1 failed',1);await observe('pytest -q','2 passed',0);}
  assert.equal(c.lastProgressAt,best);assert.deepEqual(c.testCounts.get(probeKey('bash',{command:'pytest -q'})),{passed:2,failed:0,total:2});
});

test('paired partial suite improvement grants progress without claiming successful submission',async t=>{
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Fix the baseline.',checks:['All10 tests pass.']}):JSON.stringify({replan:false,reason:'Same suite improved from5 to8 passed.',progress:[c.evidence.at(-1).id]}));
  await c.beforeStep();await observe('pytest -q','5 passed, 5 failed',1);assert.equal(c.lastProgressAt,0);
  await observe('pytest -q','8 passed, 2 failed',1);assert.equal(c.lastProgressAt,2);
  assert.equal(c.evidence.at(-1).failed,true);assert.equal(c.evidence.at(-1).progressVerified,true);
  await c.beforeStep({budgetCheckpoint:true});assert.equal(c.status.state,'running');
  for(let i=0;i<3;i++){await observe('pytest -q','5 passed, 5 failed',1);await observe('pytest -q','8 passed, 2 failed',1);}
  assert.equal(c.lastProgressAt,2);
  await observe('pytest -q','9 passed, 3 failed',1);assert.equal(c.lastProgressAt,2,'changed suite size does not establish paired progress');
  await observe('pytest -q','9 passed, 1 failed',1);assert.equal(c.lastProgressAt,c.observationCount);
});

test('an old successful check cannot justify more budget after a full stalled window',async t=>{
  let evidence;
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Fix the baseline.',checks:['Tests pass.']}):JSON.stringify({replan:false,reason:'Earlier test passed.',progress:[evidence]}));
  await c.beforeStep();await observe('pytest -q','1 passed',0);evidence=c.evidence.at(-1).id;
  for(let i=0;i<16;i++)await observe(`cat distinct_${String.fromCharCode(65+i)}`,'same irrelevant output');
  // Make the old page visible without renewing its progress timestamp.
  await c.readEvidence(evidence);
  assert.equal(await c.budgetReview(),false);
});

test('repeated evidence remains readable and advises solver without stopping',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();await observe('cat task','Task data');
  const id=c.evidence.at(-1).id;const args={id};
  for(let i=0;i<6;i++){assert.equal(c.admit('thld_evidence',args),null);assert.match(await c.readEvidence(id),/Task data/);}
  assert.equal(c.observationCount,7);assert.equal(c.status.state,'running');
});

test('numeric flag changes remain advisory proposals without blocking execution',()=>{
  const route={route:'Run benchmark with size 5000.',checks:['Pass']};
  const reply={route:'Run benchmark with size 8000.',checks:['Pass'],change:{dimension:'mechanism',before:'size 5000',after:'size 8000',reason:'Changed input.',evidence:['id']}};
  assert.equal(parseRole('planner',JSON.stringify(reply),new Set(['id']),route,'stalled').route,reply.route);
});

test('auxiliary allowance exhaustion preserves solver and reserved critic capacity',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();await observe('pytest -q','1 passed');
  c.status.roleCalls=c.policy.schedule.maxAuxCalls-2;
  assert.equal(await c.invoke('monitor','stalled'),null);assert.equal(c.status.state,'running');
  await c.beforeStep({budgetCheckpoint:true});assert.equal(c.status.state,'running');
  assert.equal(await c.beforeFinish(),null);assert.equal(c.status.state,'submitted');
});

test('failed verification steers solver repeatedly without ending the task or repeating critic calls',async t=>{
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Fix output.',checks:['Checks pass.']}):JSON.stringify({complete:true,reason:'Claimed verification.',evidence:[c.evidence.at(-1).id]}));
  await c.beforeStep();await observe('pytest -q','2 failed',1);assert.match(await c.beforeFinish(),/Verification/);
  const n=c.status.roleCalls;
  for(let i=0;i<5;i++)assert.match(await c.beforeFinish(),/Verification/);
  assert.equal(c.status.state,'running');assert.equal(c.status.roleCalls,n);
});

test('observed production schema errors accept usable advice and discard unverified references',()=>{
  const route={route:'Baseline approach.',checks:['Original requirements.']};
  const planner=parseRole('planner',JSON.stringify({route:'Use a library.',checks:'Run custom eval.',change:{before:'x'.repeat(400),evidence:['missing']}}),new Set(['abc']),route,'stalled');
  assert.equal(planner.change.before.length,400);assert.deepEqual(planner.change.evidence,[]);
  assert.equal(parseRole('planner',JSON.stringify(route),new Set(),route,'stalled').route,route.route);
  const monitor=parseRole('monitor',JSON.stringify({replan:false,progress:['@abc','invented']}),new Set(['abc']),route,'stalled');
  assert.deepEqual(monitor.progress,['abc']);
  const verdict=parseRole('critic',JSON.stringify({complete:true,evidence:['invented','Evidence abc']}),new Set(['abc']),route,'finish');
  assert.deepEqual(verdict.evidence,['abc']);
});

test('broken critic preserves native solver submission with successful execution and explicit unreviewed status',async t=>{
  const {c,observe}=await fixture(t,(req)=>req.role==='planner'?JSON.stringify({route:'Solve the task.',checks:['Verify.']}):'{malformed');
  await c.beforeStep();await observe('python custom_eval.py','Custom validation succeeded.');
  assert.match(await c.beforeFinish(),/Verification/);
  await observe('pytest -q','1 passed');
  assert.equal(await c.beforeFinish(),null);assert.equal(c.status.state,'submitted');
  assert.equal(c.status.review,'unavailable');assert.equal(c.status.officialSuccess,null);
});

test('known missing requirements survive malformed critic, exhausted auxiliary allowance and arbitrary successful reads',async t=>{
  let critiques=0;
  const {c,observe}=await fixture(t,req=>req.role==='planner'?JSON.stringify({route:'Implement.',checks:['Create output.']}):
    ++critiques===1?JSON.stringify({complete:false,reason:'Output file is missing.',evidence:[]}):'{bad');
  await c.beforeStep();await observe('ls','file list');await c.beforeFinish();
  c.status.roleCalls=100;await observe('cat image_dump','pixels');
  assert.match(await c.beforeFinish(),/Verification/);assert.deepEqual(c.blockers,['Output file is missing.']);
  assert.equal(c.status.state,'running');assert.match(c.panel(),/Output file is missing/);
});

test('numbered scratch probe writes do not reset repetition guidance',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=1;i<=5;i++)await observe(`cat > _probe${i}.py <<'EOF'\nprint('timing')\nEOF\npython _probe${i}.py`,'elapsed: 1 ms');
  c.admit('bash',{command:"cat > _probe6.py <<'EOF'\nprint('timing')\nEOF\npython _probe6.py"});
  assert.match(c.takeIntervention(),/Execution review/);assert.equal(c.status.state,'running');
  assert.notEqual(probeKey('bash',{command:'pytest',workdir:'/one'}),probeKey('bash',{command:'pytest',workdir:'/two'}));
});

test('pipeline exit0 with runtime exception is adverse evidence and cannot justify critic submission',async t=>{
  const {c,observe}=await fixture(t,(req,p,c)=>req.role==='planner'?JSON.stringify({route:'Run checks.',checks:['All pass.']}):
    JSON.stringify({complete:true,reason:'Command exit was0.',evidence:[c.evidence.at(-1).id]}));
  await c.beforeStep();await observe('python eval.py 2>&1 | tail -20','Traceback (most recent call last):\n  File "eval.py", line1\nAssertionError: incorrect output',0);
  assert.equal(c.evidence.at(-1).failed,true);assert.match(c.context().text,/reported-runtime-exception/);
  assert.match(await c.beforeFinish(),/Verification/);assert.equal(c.status.state,'running');
});

test('separate missing requirements accumulate across critiques instead of replacing one another',async t=>{
  let n=0;
  const {c,observe}=await fixture(t,req=>req.role==='planner'?JSON.stringify({route:'Implement.',checks:['All requirements.']}):
    JSON.stringify({complete:false,reason:++n===1?'First output is missing.':'Second runtime check is missing.',evidence:[]}));
  await c.beforeStep();await observe('cat first','first');await c.beforeFinish();
  await observe('cat second','second');await c.beforeFinish();
  assert.deepEqual(c.blockers,['First output is missing.','Second runtime check is missing.']);
});

test('raw readback accepts decorated IDs and unique known prefixes without guessing unknown IDs',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();await observe('cat source.py','original code');
  const id=c.evidence.at(-1).id;
  assert.match(await c.readEvidence('@'+id),/original code/);
  assert.match(await c.readEvidence(id.slice(0,15)),/original code/);
  await assert.rejects(c.readEvidence('../outside'),/Invalid evidence ID/);
});

test('recorded concentration sweep stays one probe after diagnostic redirection and a pass-through cat',()=>{
  const command=`cd /app && /opt/kz-python/bin/python3 -c "\nimport oligotm\ns='atgagcaagggcgaggagct'\nfor d in [1e-3,1e-4,1e-5,1e-6,1e-7]:\n    print(d, round(oligotm.oligotm(s, dna=d),2))\n"`;
  const key=probeKey('bash',{command});
  assert.equal(probeKey('bash',{command:command+' 2>&1 | cat'}),key);
  assert.notEqual(probeKey('bash',{command:command+' | grep Error'}),key);
  assert.notEqual(probeKey('bash',{command:'echo "text | cat"'}),probeKey('bash',{command:'echo "text"'}));
});

test('stall recovery carries the actual repeated probe and raw outcome while keeping checks admissible',async t=>{
  const {c,observe}=await fixture(t);await c.beforeStep();
  for(let i=0;i<6;i++)await observe('python unchanged_probe.py','same measurement: 42');
  const recovery=c.takeRecovery();assert.equal(recovery.repeats,6);
  assert.equal(recovery.arguments.command,'python unchanged_probe.py');assert.match(recovery.lastObservation.text,/42/);
  assert.equal(recovery.task,c.task);assert.equal(c.takeRecovery(),null);
  assert.equal(c.admit('bash',{command:'python unchanged_probe.py 2>&1 | cat'}),null);
  assert.equal(c.status.state,'running');
});
