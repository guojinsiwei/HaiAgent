import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {modules,treeDigest} from './tree-digest.mjs';

test('the local solver matches the offline-tested candidate tree',async()=>{
  const lock=JSON.parse(await readFile(new URL('./source-lock.json',import.meta.url),'utf8'));
  assert.equal(lock.parent,'6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0');
  const actual=await modules(new URL('../src/',import.meta.url));
  assert.deepEqual(actual,lock.files);
  assert.equal(treeDigest(actual),lock.candidate);
});
