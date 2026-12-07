import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Controller } from '../src/core.mjs';
import { defaultPolicy, validatePolicy, policyId } from '../src/policy.mjs';

// Retain v1 protocol compatibility fixtures; v2 has separate integration coverage.
const legacyPolicy = () => ({...defaultPolicy(),version:1});

async function setup(complete,policy=legacyPolicy()) {
  const directory=await mkdtemp(join(tmpdir(),'thld-core-'));
  return new Controller({task:'Implement sum and verify edge cases.',directory,policy,complete});
}
const plan=JSON.stringify({route:'Implement, then check zero and negatives.',checks:['zero input','negative input']});
test('long execution windows receive bounded monitoring; panels stay bounded',async()=>{
  let calls=0;
  const c=await setup(async({role})=>{calls++;return role==='monitor'?JSON.stringify({replan:false,reason:'Distinct useful checks continue.'}):plan;});
  await c.beforeStep();
  for(let i=0;i<60;i++) {
    await c.observe({id:String(i),tool:'shell',args:{cmd:`check ${i}`},text:`case ${i}: `+'x'.repeat(15000),exitCode:0});
    assert.ok((await c.beforeStep()).length < 19000);
  }
  assert.equal(calls,6);
  assert.equal(c.evidence.length,24);
  assert.ok(!(await c.beforeStep()).includes('case 0:'));
});
test('repeated failed actions trigger bounded recovery, not rejection of a later rerun',async()=>{
  const roles=[];
  const c=await setup(async({role})=>{
    roles.push(role);
    if(role==='monitor') return JSON.stringify({replan:true,reason:'Repeated assertion failure requires inspecting the implementation.'});
    if(roles.length===1) return plan;
    return JSON.stringify({route:'Derive the summation invariant before repairing the loop.',checks:['zero input','negative input'],change:{dimension:'mechanism',before:'Patch boundary cases individually',after:'Derive the loop invariant',reason:'Repeated mismatches show the local patches are insufficient.',evidence:[c.evidence.at(-1).id]}});
  });
  await c.beforeStep();
  for(let i=0;i<3;i++) {
    await c.observe({id:String(i),tool:'shell',args:{cmd:'test'},text:'assert 2 == 3 failed',exitCode:1});
    await c.beforeStep();
  }
  assert.deepEqual(roles,['planner','monitor','planner']);
  assert.equal(c.status.protocolErrors,0);
  await c.observe({id:'fix',tool:'shell',args:{cmd:'test'},text:'2 tests passed',exitCode:0});
  await c.beforeStep();
  assert.equal(c.streak,0);
});
test('critic rejects invented evidence and unchanged repeated finish without repair calls',async()=>{
  const c=await setup(async({role})=>role==='critic'?JSON.stringify({complete:true,evidence:['invented'],reason:'Done'}):plan);
  await c.beforeStep();
  await c.observe({id:'1',tool:'shell',text:'PASS',args:{},exitCode:0});
  assert.match(await c.beforeFinish(),/invalid/);
  assert.equal(c.status.protocolErrors,1);
  await assert.rejects(()=>c.beforeFinish(),/no new execution evidence/);
  assert.equal(c.status.roleCalls,2);
});
test('critic can approve shown actual evidence; official grade remains external',async()=>{
  let evidenceId;
  const c=await setup(async({role})=>role==='critic'?JSON.stringify({complete:true,evidence:[evidenceId],reason:'The shown test covers both required boundaries.'}):plan);
  await c.beforeStep();
  const summary=await c.observe({id:'1',tool:'shell',args:{cmd:'test'},text:'zero: PASS\nnegative: PASS',exitCode:0});
  evidenceId=JSON.parse(summary).id;
  assert.equal(await c.beforeFinish(),null);
  assert.equal(c.status.state,'completed');
  assert.equal(c.status.score,undefined);
  assert.match(await c.readEvidence(evidenceId,{start:1,count:1}),/zero/);
  const events=(await readFile(join(c.directory,'events.jsonl'),'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(events[0].type,'policy_activated');
});
test('policy restricts evolvable surface; identity ignores serialization order',()=>{
  const p=legacyPolicy();
  assert.equal(policyId(p),policyId(Object.fromEntries(Object.entries(p).reverse())));
  p.budget=100000;
  assert.throws(()=>validatePolicy(p),/fields/);
  const q=legacyPolicy();q.flow.finish=['planner'];
  assert.throws(()=>validatePolicy(q),/critic/);
  q.flow.finish=['critic'];q.flow.stalled=['monitor','monitor'];
  assert.throws(()=>validatePolicy(q),/flow/);
});
test('role protocol failures are recorded once and never silently repaired',async()=>{
  const c=await setup(async()=>'{bad json');
  await c.beforeStep();
  for(let i=0;i<4;i++) await c.beforeStep();
  assert.equal(c.status.roleCalls,1);
  assert.equal(c.status.protocolErrors,1);
});
