import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdir, mkdtemp, readFile, writeFile } from 'node:fs/promises';
import { writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { FullTask } from '../src/full-task.mjs';
import { Policy } from '../src/policy.mjs';
import { installFull } from '../src/full-integration.mjs';
import { saveCheckpoint } from '../src/checkpoints.mjs';

// Real production beforeStep and checkpoint serialization; the fake transport
// dispatches the actual node restore helper in a separate process, with no API.
async function rollbackFixture(mode) {
  const runtime=fileURLToPath(new URL('../.runtime/',import.meta.url));
  await mkdir(runtime,{recursive:true});
  const base=await mkdtemp(path.join(runtime,'rollback-repair-'));
  const root=path.join(base,'task'),checkpointDir=path.join(base,'checkpoints'),file=path.join(base,'state.json');
  await mkdir(root);await mkdir(checkpointDir);
  await writeFile(path.join(root,'check.py'),'original');
  const target=await saveCheckpoint(root,checkpointDir,'C1');
  if(mode==='corrupt_snapshot')await writeFile(path.join(target.path,'files','check.py'),'corrupted snapshot');
  await writeFile(path.join(root,'check.py'),'bad2');
  const config={backtracking:true,monitorEnabled:false,criticEnabled:false,semanticPlannerEnabled:false};
  const entry={agent:{},checkpointDir,full:new FullTask(config),policy:new Policy(config)};
  entry.full.state.checkpoints=[target];
  const events=[],calls=[];
  let interrupt=mode==='interrupted';
  const ctx={on(){},tools:{register(){},async execute(exec){
    calls.push(exec.callId);
    const argv=[...exec.arguments.command.matchAll(/'([^']*)'/g)].map(x=>x[1]);
    assert.equal(argv[0],process.execPath);assert.equal(argv[2],root);
    if(mode==='missing_helper')argv[1]=path.join(base,'missing-restore-checkpoint.mjs');
    const result=await promisify(execFile)(process.execPath,argv.slice(1));
    return {isError:false,value:{exitCode:0,stdout:{text:result.stdout,truncated:false}}};
  }}};
  const hooks=installFull(ctx,{input:config,root,audit:base,stateFor:()=>entry,entries:new Map(),persist(e,event,detail){
    events.push({event,...structuredClone(detail)});
    writeFileSync(file,JSON.stringify({full:e.full.snapshot(),policy:e.policy.state}));
    if(event==='rollback_started'&&interrupt){interrupt=false;throw new Error('simulated interruption after durable admission');}
  }});
  return {root,target,entry,events,calls,file,async step(id=target.id){
    entry.full.state.pendingRollback=id;
    return hooks.beforeStep({agent:entry.agent,messages:[],signal:new AbortController().signal});
  },async restore(){
    const saved=JSON.parse(await readFile(file,'utf8'));
    entry.full=new FullTask(config,saved.full);entry.policy=new Policy(config,saved.policy);
  }};
}

for(const mode of ['missing_helper','corrupt_snapshot'])test(`V7 ${mode}: a failed real restore is not repeated, including after state restoration`,async()=>{
  const f=await rollbackFixture(mode);
  assert.equal(await f.step(),true);
  assert.equal(f.calls.length,1);assert.equal(f.entry.full.state.rollbacks,0);
  assert.equal(await readFile(path.join(f.root,'check.py'),'utf8'),'bad2');
  const failure=f.events.find(e=>e.event==='rollback_unavailable');
  assert.match(failure.error,mode==='missing_helper'?/MODULE_NOT_FOUND/:/checkpoint corruption/);
  assert.equal(await f.step(),true);assert.equal(f.calls.length,1);
  await f.restore();assert.equal(await f.step(),true);assert.equal(f.calls.length,1);
  assert.equal(f.events.filter(e=>e.event==='rollback_duplicate_suppressed').length,2);
  assert.equal(f.entry.full.state.termination,undefined);
  // A genuine file repair changes the source state, so a later recovery remains
  // available. The original successful-restore cap is unchanged.
  await writeFile(path.join(f.root,'check.py'),'bad3');
  assert.equal(await f.step(),true);assert.equal(f.calls.length,2);
  assert.equal(new Set(f.calls).size,2);assert.equal(f.entry.full.state.rollbacks,0);
  // A different checkpoint is a distinct target, even from the same workspace.
  f.entry.full.state.checkpoints.push({...f.target,id:'C2'});
  assert.equal(await f.step('C2'),true);assert.equal(f.calls.length,3);
});

test('V7 an interrupted restore admission remains non-replayable after restoring task state',async()=>{
  const f=await rollbackFixture('interrupted');
  await assert.rejects(f.step(),/simulated interruption after durable admission/);
  assert.equal(f.calls.length,0);
  await f.restore();assert.equal(await f.step(),true);assert.equal(f.calls.length,0);
  assert.equal(Object.values(f.entry.full.state.rollbackAttempts)[0].status,'attempting');
  assert.equal(f.entry.full.state.rollbacks,0);
  assert.equal(await readFile(path.join(f.root,'check.py'),'utf8'),'bad2');
  assert.equal(f.events.filter(e=>e.event==='rollback_duplicate_suppressed').length,1);
});
