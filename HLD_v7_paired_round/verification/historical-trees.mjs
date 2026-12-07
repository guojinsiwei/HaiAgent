import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {modules,treeDigest} from './tree-digest.mjs';

test('workspace ancestors and source deltas match the candidate lock',async()=>{
  const lock=JSON.parse(await readFile(new URL('source-lock.json',import.meta.url)));
  for(const [key,path,changes] of [
    ['parent','../../HLD_v7_paired_repair/src/',lock.changes_from_parent],
    ['frozen','../../HLD_cli/.runtime/historical-baseline/src/',lock.changes_from_v7]
  ]) {
    const tree=await modules(new URL(path,import.meta.url));
    assert.equal(treeDigest(tree),lock[key]);
    const names=[...new Set([...Object.keys(tree),...Object.keys(lock.files)])].sort();
    assert.deepEqual(names.filter(name=>tree[name]!==lock.files[name]),changes);
  }
});
