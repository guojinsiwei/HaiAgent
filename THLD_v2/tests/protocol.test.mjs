import test from 'node:test';
import assert from 'node:assert/strict';
import { ExplorationKernel } from '../src/runtime.mjs';
import { readFile } from 'node:fs/promises';

test('all six recorded production planner replies reach solver admission offline', async () => {
  const fixtures = JSON.parse(await readFile(new URL('./fixtures/planner-v011.json', import.meta.url), 'utf8'));
  assert.equal(fixtures.length, 6);
  for (const fixture of fixtures) {
    let calls = 0;
    const kernel = new ExplorationKernel({ task: fixture.originalTask, complete: async () => { calls++; return JSON.stringify(fixture.reply); } });
    await kernel.beforeStep();
    assert.equal(calls, 1, fixture.task);
    assert.ok(kernel.goals.get('G1'), fixture.task);
    assert.equal(kernel.admit({ id: 'probe', tool: 'bash', args: { command: 'ls' } }).allow, true, fixture.task);
  }
});

const route = { obligation: 'G0', claim: 'Inspect public inputs', test: 'read task file', expected: 'input facts' };
test('historical add_subgoal shape opens route and admits solver tool', async () => {
  const kernel = new ExplorationKernel({ task: 'fixture', complete: async () => JSON.stringify({ route, goalOperations: [{ op: 'add_subgoal', parent: 'G0', text: 'Inspect inputs' }] }) });
  await kernel.beforeStep();
  assert.equal(kernel.goals.get('G1').text, 'Inspect inputs');
  assert.equal(kernel.admit({ id: 'probe', tool: 'bash', args: { command: 'ls' } }).allow, true);
});
test('invalid transaction is corrected without partially adding goals', async () => {
  let calls = 0;
  const kernel = new ExplorationKernel({ task: 'fixture', complete: async ({ prompt }) => {
    if (calls++) { assert.match(prompt, /correction/); return JSON.stringify({ route, goalOperations: [] }); }
    return JSON.stringify({ route, goalOperations: [{ op: 'add', parent: 'G0', text: 'A', requires: [] }, { op: 'dependencies', id: 'missing', requires: [] }] });
  } });
  await kernel.beforeStep();
  assert.equal(calls, 2);
  assert.equal(kernel.goals.list().length, 1);
});
test('repeated malformed planner replies leave solver runnable', async () => {
  let calls = 0;
  const kernel = new ExplorationKernel({ task: 'fixture', complete: async () => { calls++; return 'invalid'; } });
  await kernel.beforeStep();
  assert.equal(calls, 3);
  assert.equal(kernel.status.state, 'running');
  assert.equal(kernel.admit({ id: 'probe', tool: 'bash', args: { command: 'ls' } }).allow, true);
});
test('provider errors propagate immediately without format retry', async () => {
  let calls = 0;
  const kernel = new ExplorationKernel({ task: 'fixture', complete: async () => { calls++; throw new Error('unknown transport'); } });
  await assert.rejects(kernel.beforeStep(), /unknown transport/);
  assert.equal(calls, 1);
});
