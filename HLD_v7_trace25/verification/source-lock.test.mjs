import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readdir,readFile} from 'node:fs/promises';
import test from 'node:test';

const sha=value=>createHash('sha256').update(value).digest('hex');
async function modules(path) {
  const root=new URL(path,import.meta.url);
  const names=(await readdir(root)).filter(name=>name.endsWith('.mjs')).sort();
  return Object.fromEntries(await Promise.all(names.map(async name=>[name,sha(await readFile(new URL(name,root)))])));
}
test('candidate, tested parent and frozen V7 match their pinned source trees',async()=>{
  const lock=JSON.parse(await readFile(new URL('source-lock.json',import.meta.url)));
  const parent=await modules('../../HLD_v7_paired_repair/src/');
  const frozen=await modules('../../HLD_cli/.runtime/historical-baseline/src/');
  const current=await modules('../src/');
  assert.equal(lock.parent,'6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0');
  assert.equal(lock.frozen,'7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053');
  assert.deepEqual(current,lock.files);
  for(const [key,tree] of [['candidate',current],['parent',parent],['frozen',frozen]]) {
    assert.equal(sha(JSON.stringify(tree)),lock[key]);
  }
  const delta=base=>[...new Set([...Object.keys(current),...Object.keys(base)])].sort().filter(k=>base[k]!==current[k]);
  assert.deepEqual(delta(parent),lock.changes_from_parent);
  assert.deepEqual(delta(frozen),lock.changes_from_v7);
});
