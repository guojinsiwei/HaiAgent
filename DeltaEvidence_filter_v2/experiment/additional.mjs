import {createHash} from 'node:crypto';
import {readFile} from 'node:fs/promises';
import {decodeTrace} from '../../DeltaEvidence_filter/experiment/traces.mjs';

const root = new URL('../../', import.meta.url);
const source = new URL('./additional-manifest.json', import.meta.url);
const devManifest = new URL('../../DeltaEvidence_filter/experiment/trace-manifest.json', import.meta.url);

// All available paired AppWorld traces in the disagreement audit, plus two
// repository-maintenance tasks not used in the earlier SWE replay. Only the
// native tool interface was recorded; AppWorld actions inside Python cells
// are not counted as separately observed calls.
export async function loadAdditional() {
  const [rows, dev] = await Promise.all([source,devManifest].map(async url => JSON.parse(await readFile(url,'utf8'))));
  const prior = new Set(dev.map(row => row.taskId));
  const byTask = new Map();
  for (const row of rows) {
    if (prior.has(row.taskId)) throw new Error('Additional task overlaps development: ' + row.taskId);
    const hosts = byTask.get(row.taskId) ?? new Set();
    if (!['HLD','Recuris'].includes(row.host) || hosts.has(row.host)) throw new Error('Invalid pair: ' + row.taskId);
    hosts.add(row.host);
    byTask.set(row.taskId,hosts);
  }
  if ([...byTask.values()].some(hosts=>hosts.size!==2)) throw new Error('Unpaired additional task');
  const runs = [], provenance = [];
  for (const row of rows) {
    const bytes = await readFile(new URL(row.path,root));
    if (bytes.length!==row.bytes || createHash('sha256').update(bytes).digest('hex')!==row.archiveSha256)
      throw new Error('Additional archive changed: ' + row.taskId);
    const {steps,quality} = decodeTrace(bytes,row.inputFormat==='numbered-dsh');
    if (!steps.length || !quality.labelledBatches) throw new Error('No observable decision: ' + row.taskId);
    const record = {...row,quality};
    provenance.push(record);
    runs.push({...record,steps});
  }
  return {runs,provenance};
}
