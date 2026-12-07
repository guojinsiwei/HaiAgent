import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {modules,treeDigest} from './tree-digest.mjs';

test('the local solver matches the offline-tested candidate tree',async()=>{
  const lock=JSON.parse(await readFile(new URL('./source-lock.json',import.meta.url),'utf8'));
  assert.equal(lock.parent,'7dbec88c91fe61575c36ee64539faeb898cf06efc1402b3d1d0216fe49fac400');
  const actual=await modules(new URL('../src/',import.meta.url));
  assert.deepEqual(actual,lock.files);
  assert.equal(treeDigest(actual),lock.candidate);
});
