import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {modules,treeDigest} from './tree-digest.mjs';

test('candidate sources match the locked release tree',async()=>{
  const lock=JSON.parse(await readFile(new URL('source-lock.json',import.meta.url)));
  const current=await modules(new URL('../src/',import.meta.url));
  assert.equal(lock.parent,'6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0');
  assert.equal(lock.frozen,'7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053');
  assert.deepEqual(current,lock.files);
  assert.equal(treeDigest(current),lock.candidate);
});
