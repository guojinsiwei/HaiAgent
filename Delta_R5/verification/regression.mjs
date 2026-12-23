import {spawnSync} from 'node:child_process';
import {readdirSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const workspace = fileURLToPath(new URL('../../', import.meta.url));
const args = process.argv.slice(2);
if (args.length > 1 || args.length === 1 && args[0] !== '--frozen')
  throw new Error('Usage: node verification/regression.mjs [--frozen]');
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
const promptControl = '^frozen and candidate Solver receive the same public input, tool definitions and native action before submission$';
const arm = args.includes('--frozen') ? 'frozen' : 'delta2';
function suite(loader, options) {
  const result = spawnSync(process.execPath, [
    '--no-warnings',
    '--loader', new URL('../../HLD_cli/scripts/offline-dependency-loader.mjs', import.meta.url).href,
    '--loader', new URL(loader, import.meta.url).href,
    '--test', '--test-concurrency=2', ...options
  ], {stdio:'inherit', cwd:workspace, env:{...process.env, DELTA2_REGRESSION_ARM:arm}});
  if (result.error) throw result.error;
  return result.status ?? 1;
}

// This one control asserts byte equality with the pre-Delta prompt. Run its
// original pair, then exercise Delta's changed delivery semantics on the arm.
console.log('Pre-Delta prompt control (original paired arm)');
const controlStatus = suite('../../HLD_v7_paired_repair/verification/parent-tests-loader.mjs', [
  '--test-name-pattern=' + promptControl,
  path.join(workspace,'HLD_v7_iteration/verification/review-boundaries.test.mjs')
]);
console.log('Inherited behavioral tests:', arm);
const armStatus = suite('./regression-loader.mjs', ['--test-skip-pattern=' + promptControl, ...cases]);
process.exitCode = controlStatus || armStatus;
