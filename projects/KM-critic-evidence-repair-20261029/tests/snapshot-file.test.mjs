import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {persistSnapshot} from '../src/snapshot-file.mjs';

test('a transient replace lock preserves the old checkpoint until the atomic replacement succeeds',async t=>{
  const folder=await fs.mkdtemp(path.join(os.tmpdir(),'suz-snapshot-'));
  t.after(()=>fs.rm(folder,{recursive:true,force:true}));
  const target=path.join(folder,'controller.json');await fs.writeFile(target,'{"step":0}');
  const rename=fs.rename;let calls=0;
  t.mock.method(fs,'rename',async(...args)=>{
    calls++;
    assert.equal(JSON.parse(await fs.readFile(target,'utf8')).step,0);
    if(calls<=2)throw Object.assign(new Error('sharing violation'),{code:'EPERM'});
    return rename(...args);
  });
  await persistSnapshot(folder,{step:1});
  assert.equal(calls,3);assert.deepEqual(JSON.parse(await fs.readFile(target,'utf8')),{step:1});
});
test('persistent replace failures are bounded and retain the prior checkpoint',async t=>{
  const folder=await fs.mkdtemp(path.join(os.tmpdir(),'suz-snapshot-'));
  t.after(()=>fs.rm(folder,{recursive:true,force:true}));
  const target=path.join(folder,'controller.json');await fs.writeFile(target,'{"step":0}');
  let calls=0;t.mock.method(fs,'rename',async()=>{calls++;throw Object.assign(new Error('locked'),{code:'EBUSY'});});
  await assert.rejects(()=>persistSnapshot(folder,{step:1}),/locked/);
  assert.equal(calls,5);assert.equal(JSON.parse(await fs.readFile(target,'utf8')).step,0);
});
