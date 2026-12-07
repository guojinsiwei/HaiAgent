import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile,readdir} from 'node:fs/promises';
import test from 'node:test';

const sha = data => createHash('sha256').update(data).digest('hex');
const mother = '6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0';

async function tree(relativeDir) {
  const dir = new URL(relativeDir, import.meta.url);
  const names = (await readdir(dir)).filter(name => name.endsWith('.mjs')).sort();
  return Object.fromEntries(await Promise.all(names.map(async name =>
    [name, sha(await readFile(new URL(name, dir)))])));
}

test('the recorded 25-task mother and the candidate match the exact verified module trees', async () => {
  const parent = await tree('../../HLD_v7_paired_repair/src/');
  const candidate = await tree('../src/');
  const lock = JSON.parse(await readFile(new URL('source-lock.json',import.meta.url)));
  assert.equal(sha(JSON.stringify(parent)), mother);
  assert.equal(lock.parent, mother);
  assert.deepEqual(candidate, lock.files);
  assert.equal(sha(JSON.stringify(candidate)), lock.candidate);
  const delta = [...new Set([...Object.keys(parent),...Object.keys(candidate)])]
    .sort().filter(name => candidate[name] !== parent[name]);
  assert.deepEqual(delta, ['evidence-delivery.mjs','panel-updates.mjs','plugin.mjs','receipt-history.mjs']);
  assert.deepEqual(delta, lock.changes_from_parent);
  const replay = JSON.parse(await readFile(new URL('replay-25.json',import.meta.url)));
  assert.equal(replay.mother, mother);
  assert.equal(replay.candidate, lock.candidate);
  for (const name of delta) assert.equal(replay.candidate_modules[name], candidate[name], name);
});
