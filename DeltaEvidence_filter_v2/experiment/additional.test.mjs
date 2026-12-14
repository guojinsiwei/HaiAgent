import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {loadAdditional} from './additional.mjs';

const root = new URL('../../',import.meta.url);
const json = async relative => JSON.parse(await readFile(new URL(relative,root),'utf8'));

test('held-out simulator and SWE pairs bind to their original audited attempts',async () => {
  const records = await loadAdditional();
  const audit = 'reports/hld-vs-recuris-losses-20261022/evidence/';
  const index = await json(audit+'index.json');
  const sources = await json('projects/appworld-hld-recuris70-20261020/source-lock.json');
  const tb2Sources = await json('projects/tb2-hld-recuris50-20261020/algorithm-source-lock.json');
  const kernel = Object.entries(sources).filter(([name]) => name.startsWith('hld/'));
  assert.equal(kernel.length,36);
  for (const [name,digest] of kernel) assert.equal(tb2Sources['kz/'+name.slice(4)],digest);
  assert.equal(sources['recuris-dsh/src/plugin.mjs'],tb2Sources['recuris-dsh/src/plugin.mjs']);
  assert.equal(records.runs.length,10);
  for (const record of records.provenance) {
    const original = index.find(x => x.task===record.taskId);
    const host = record.host.toLowerCase();
    const info = await json(audit+original.folder+'/'+host+'/info.json');
    assert.equal(info.files[original.arms[host].live+'/dsh.jsonl'],record.originalDshSha256);
    assert.equal(original.arms[host].score,record.score);
    if (record.benchmark==='SWEPro') {
      const other = records.provenance.find(r => r.taskId===record.taskId && r.host!==record.host);
      assert.equal(record.baseCommit,other.baseCommit);
      assert.equal(record.imageId,other.imageId);
      assert.equal(record.archiveSha256,record.originalDshSha256);
    }
  }
});
