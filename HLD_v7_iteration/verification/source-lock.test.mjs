import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, readdir} from 'node:fs/promises';
import test from 'node:test';

const parent = 'd6bb49b50714b5e9c5f8772406f08f9e426f4cae2d7c22ed66f14ce366b7ce56';
const frozen = '7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053';
const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const here = name => new URL(name, import.meta.url);
async function moduleHashes(directory) {
  const names = (await readdir(directory)).filter(name => name.endsWith('.mjs')).sort();
  return Object.fromEntries(await Promise.all(names.map(async name =>
    [name, digest(await readFile(new URL(name, directory)))])));
}
const changed = (a, b) => [...new Set([...Object.keys(a), ...Object.keys(b)])].sort()
  .filter(name => a[name] !== b[name]);

test('release and its two ancestors match their pinned source trees and declared changes', async () => {
  const lock = JSON.parse(await readFile(here('source-lock.json'), 'utf8'));
  const original = await moduleHashes(here('../../HLD_v7_selective/src/'));
  const baseline = await moduleHashes(here('../../HLD_cli/.runtime/historical-baseline/src/'));
  const current = await moduleHashes(here('../src/'));
  assert.equal(digest(JSON.stringify(original, Object.keys(original).sort())), parent);
  assert.equal(digest(JSON.stringify(baseline)), frozen);
  assert.equal(lock.parent, parent);
  assert.equal(lock.frozen, frozen);
  assert.deepEqual(current, lock.files);
  assert.equal(digest(JSON.stringify(current)), lock.candidate);
  assert.deepEqual(changed(original, current), lock.changes_from_parent);
  assert.deepEqual(changed(baseline, current), lock.changes_from_v7);
  for (const name of ['budget.mjs', 'checkpoints.mjs', 'background-jobs.mjs', 'completion.mjs']) {
    assert.equal(current[name], original[name], name);
  }
});
