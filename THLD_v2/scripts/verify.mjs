import { spawnSync } from 'node:child_process';
import { readFile, writeFile, mkdir, readdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { createHash } from 'node:crypto';
import { Workflow } from '../src/policy.mjs';

const root = resolve(new URL('..', import.meta.url).pathname.replace(/^\/(.:\/)/, '$1'));
const policy = new Workflow(JSON.parse(await readFile(resolve(root, 'policies/default.json'), 'utf8')));
async function sourceFiles(directory, prefix = '') {
  const rows = [];
  for (const entry of await readdir(directory, { withFileTypes: true })) {
    const relative = prefix ? `${prefix}/${entry.name}` : entry.name;
    if (entry.isDirectory()) rows.push(...await sourceFiles(resolve(directory, entry.name), relative));
    else rows.push(relative);
  }
  return rows;
}
const files = ['package.json', 'npm-shrinkwrap.json', ...(await sourceFiles(resolve(root, 'src'), 'src')), ...(await sourceFiles(resolve(root, 'policies'), 'policies'))].sort();
const hashes = {};
for (const file of files) hashes[file] = createHash('sha256').update(await readFile(resolve(root, file))).digest('hex');
const sourceIdentity = createHash('sha256').update(JSON.stringify(hashes)).digest('hex');
const tests = (await readdir(resolve(root, 'tests'))).filter(name => name.endsWith('.test.mjs')).sort().map(name => `tests/${name}`);
const test = spawnSync(process.execPath, ['--test', ...tests], { cwd: root, shell: false, encoding: 'utf8' });
await mkdir(resolve(root, 'verification'), { recursive: true });
const receipt = { at: new Date().toISOString(), version: '0.1.2', workflowId: policy.identity, sourceIdentity, hashes, exitCode: test.status, stdout: test.stdout, stderr: test.stderr, paidModelCalls: 0 };
await writeFile(resolve(root, 'verification/offline.json'), JSON.stringify(receipt, null, 2));
process.stdout.write(test.stdout); process.stderr.write(test.stderr);
if (test.status) process.exit(test.status);
