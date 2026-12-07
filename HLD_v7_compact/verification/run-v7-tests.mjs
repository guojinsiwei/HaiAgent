import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const absolute = name => fileURLToPath(new URL(name, import.meta.url));
const suites = [
  'host', 'full', 'advisory', 'evidence-control', 'evidence-control-2',
  'exploration-learning', 'exploration-trigger', 'hld-public-contract',
  'memory-repair4', 'persistence', 'persistence-engineering', 'policy',
  'recovery-clock-repair5', 'recovery-integration-repair5',
  'recovery-restore-review-repair5', 'shell-receipts-repair5',
  'shell-integration-repair5', 'strategy-execution-repair4',
  'subgoal-repair4', 'subgoal-edge-repair5', 'subgoal-controller-repair5',
  'task-instruction-repair4','unlimited-budget'
];
const run = spawnSync(process.execPath, [
  '--no-warnings', '--loader', new URL('../../HLD_cli/scripts/offline-dependency-loader.mjs',import.meta.url).href,
  ...(process.argv.includes('--baseline') ? [] : ['--loader',new URL('v7-regression-loader.mjs',import.meta.url).href]),
  '--test','--test-concurrency=2',
  ...suites.map(name=>absolute('../../HLD_cli/.runtime/historical-baseline/tests/'+name+'.test.mjs'))
], {stdio:'inherit'});
if(run.error)throw run.error;
process.exitCode=run.status??1;
