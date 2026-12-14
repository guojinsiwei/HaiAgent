import {spawnSync} from 'node:child_process';
import {readdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const workspace = fileURLToPath(new URL('../../', import.meta.url));
const suites = ['HLD_v7_iteration', 'HLD_v7_paired_repair'];
const cases = suites.flatMap(name => {
  const dir = path.join(workspace, name, 'verification');
  return readdirSync(dir)
    .filter(file => file.endsWith('.test.mjs') && file !== 'source-lock.test.mjs')
    .map(file => path.join(dir, file));
});
for (const file of ['delivery-host.test.mjs', 'receipt-binding.test.mjs']) {
  cases.push(path.join(workspace, 'HLD_v7_evidence_delta', 'verification', file));
}
const result = spawnSync(process.execPath, [
  '--no-warnings',
  '--loader', new URL('../../HLD_cli/scripts/offline-dependency-loader.mjs', import.meta.url).href,
  '--loader', new URL('./regression-loader.mjs', import.meta.url).href,
  '--test', '--test-concurrency=2',
  // Old assertion explicitly requires the pre-Delta full solver prompt.
  '--test-skip-pattern=^frozen and candidate Solver receive the same public input, tool definitions and native action before submission$',
  ...cases,
], {stdio:'inherit', cwd:workspace});
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
