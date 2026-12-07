import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {modules,treeDigest} from './tree-digest.mjs';

test('the local solver matches the offline-tested candidate tree',async()=>{
  const lock=JSON.parse(await readFile(new URL('./source-lock.json',import.meta.url),'utf8'));
  assert.equal(lock.parent,'e73e8900e4be8680d338b78dd705d80650cf6851adda75174322eebd0c3dfebd');
  const actual=await modules(new URL('../src/',import.meta.url));
  assert.deepEqual(actual,lock.files);
  assert.equal(treeDigest(actual),lock.candidate);
});
