import {test} from 'node:test';
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createInterface} from 'node:readline';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {fileURLToPath} from 'node:url';
import {policyHash} from '../src/evolution-policy.mjs';

const root = fileURLToPath(new URL('..', import.meta.url));
const policy={schema_version:1,kind:'defer_productive_route_review',max_deferrals:1,scope:{benchmarks:['osworld']}};
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';

test('real RPC accepts policy config, logs decisions and persists policy binding',async t=>{
  const folder=await fs.mkdtemp(path.join(os.tmpdir(),'yz-evolution-rpc-'));
  const child=spawn(process.execPath,[path.join(root,'src/rpc.mjs')],{stdio:['pipe','pipe','pipe']});
  const pending=new Map();let serial=0,stderr='';
  const reader=createInterface({input:child.stdout});
  reader.on('line',line=>{
    const value=JSON.parse(line),request=pending.get(value.request_id);
    if(request){pending.delete(value.request_id);clearTimeout(request.timer);request.resolve(value);}
  });
  child.stderr.on('data',chunk=>{stderr+=chunk;});
  child.on('exit',code=>{
    for(const request of pending.values()){clearTimeout(request.timer);request.reject(new Error(`RPC exited ${code}: ${stderr}`));}
    pending.clear();
  });
  const call=(op,args={})=>new Promise((resolve,reject)=>{
    const request_id=++serial;
    const timer=setTimeout(()=>{pending.delete(request_id);reject(new Error(`RPC timeout: ${op}`));},10000);
    pending.set(request_id,{resolve,reject,timer});
    child.stdin.write(JSON.stringify({request_id,op,...args})+'\n');
  });
  t.after(async()=>{
    reader.close();child.kill();
    for(const request of pending.values())clearTimeout(request.timer);
    await fs.rm(folder,{recursive:true,force:true});
  });
  assert.equal((await call('ping')).result.protocol,2);
  const config={taskId:'rpc-policy',instruction:'Inspect the visible page',adaptiveRecovery:true,
    benchmark:'osworld',evolutionPolicy:policy,evolutionMode:'shadow'};
  assert.equal((await call('init',{directory:folder,config})).ok,true);
  assert.equal((await call('observe',{value:{base64:png}})).ok,true);
  const schedule=await call('schedule');assert.equal(schedule.ok,true);
  const snapshot=await call('snapshot');assert.equal(snapshot.ok,true);
  assert.equal(snapshot.result.harnessEvolution.policy_hash,policyHash(policy));
  const event=snapshot.result.events.find(event=>event.type==='evolution_schedule_decision');
  assert.equal(event.mode,'shadow');assert.equal(event.changed,false);
  assert.deepEqual(event.baseline_schedule,event.effective_schedule);
  const saved=JSON.parse(await fs.readFile(path.join(folder,'controller.json'),'utf8'));
  assert.equal(saved.harnessEvolution.policy_hash,policyHash(policy));
});
