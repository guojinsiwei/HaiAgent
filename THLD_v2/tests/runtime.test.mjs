import test from 'node:test';
import assert from 'node:assert/strict';
import { ExplorationKernel } from '../src/runtime.mjs';

const planner = (claim = 'implementation has a defect') => JSON.stringify({ route: { obligation: 'G0', claim, test: 'run one public check', expected: 'a distinct result' }, goalOperations: [] });
const monitor = ({ replan = true, outcome = 'refuted' } = {}) => JSON.stringify({ routeOutcome: outcome, progress: false, replan, reason: 'the observation refuted this route', goalOperations: [] });

function scripted(replies) {
  const calls = [];
  return { calls, complete: async input => { calls.push(input); const reply = replies[input.role]; return typeof reply === 'function' ? reply(input, calls) : reply; } };
}

test('planner opens an explicit falsifiable route before solver execution', async () => {
  const script = scripted({ planner: planner() });
  const kernel = new ExplorationKernel({ task: 'fix the project', complete: script.complete });
  await kernel.beforeStep();
  assert.equal(script.calls[0].role, 'planner');
  assert.equal(kernel.hypotheses.active().claim, 'implementation has a defect');
  assert.match(kernel.panel(), /run one public check/);
});

test('same experiment is bounded on an unchanged world and triggers semantic replan', async () => {
  let plans = 0;
  const script = scripted({ planner: () => planner(`route-${++plans}`), monitor: monitor() });
  const kernel = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await kernel.beforeStep();
  for (let i = 0; i < 2; i++) {
    assert.equal(kernel.admit({ id: `c${i}`, tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' }).allow, true);
    kernel.observe({ id: `c${i}`, tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app', text: '1 failed', exitCode: 1 });
  }
  const denied = kernel.admit({ id: 'c2', tool: 'bash', args: { command: 'pytest -q 2>&1 | cat' }, cwd: '/app' });
  assert.equal(denied.allow, false);
  assert.match(denied.reason, /same artifact versions/);
  const oldEpoch = kernel.epoch;
  await kernel.beforeStep();
  assert.equal(kernel.epoch, oldEpoch + 1);
  assert.deepEqual(script.calls.map(call => call.role), ['planner', 'monitor', 'planner']);
});

test('successful mutation advances artifact world and permits the same verification again', async () => {
  const script = scripted({ planner: planner() });
  const kernel = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await kernel.beforeStep();
  assert.equal(kernel.admit({ id: 'r1', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' }).allow, true);
  kernel.observe({ id: 'r1', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app', text: '1 failed', exitCode: 1 });
  assert.equal(kernel.admit({ id: 'w1', tool: 'edit', args: { path: '/app/a.py' }, cwd: '/app' }).allow, true);
  kernel.observe({ id: 'w1', tool: 'edit', args: { path: '/app/a.py' }, cwd: '/app', text: 'updated', exitCode: 0 });
  assert.equal(kernel.admit({ id: 'r2', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' }).allow, true);
});

test('rewriting identical scratch content cannot evade the repeated-experiment gate', async () => {
  const script = scripted({ planner: planner() });
  const kernel = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await kernel.beforeStep();
  const args = { command: "cat > /tmp/probe.py <<'EOF'\nprint(1)\nEOF" };
  for (let index = 0; index < 3; index++) {
    const id = `w${index}`;
    assert.equal(kernel.admit({ id, tool: 'bash', args, cwd: '/app' }).allow, true);
    kernel.observe({ id, tool: 'bash', args, cwd: '/app', text: '', exitCode: 0 });
  }
  assert.equal(kernel.admit({ id: 'w3', tool: 'bash', args, cwd: '/app' }).allow, false);
  assert.equal(kernel.artifacts.list().find(item => item.key === '/tmp/probe.py').version, 1);
});

test('critic cannot accept completion with invented or missing evidence', async () => {
  const script = scripted({ planner: planner(), critic: JSON.stringify({ accept: true, evidence: ['ev-invented'], checks: [{ obligation: 'G0', satisfied: true, evidence: ['ev-invented'], reason: 'claimed' }] }) });
  const kernel = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await kernel.beforeStep();
  assert.match(await kernel.beforeFinish({ answer: 'done' }), /Completion was rejected/);
  assert.equal(kernel.status.state, 'running');
});

test('critic rejection continues solving and acceptance submits without claiming official score', async () => {
  let accept = false;
  const script = scripted({ planner: planner(), critic: () => JSON.stringify({ accept, evidence: accept ? [evidence] : [], checks: [{ obligation: 'G0', satisfied: accept, evidence: accept ? [evidence] : [], reason: accept ? 'public test passed' : 'public test has not passed' }] }) });
  const kernel = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await kernel.beforeStep();
  kernel.admit({ id: 't', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' });
  kernel.observe({ id: 't', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app', text: '1 passed', exitCode: 0 });
  const evidence = kernel.recent.at(-1).evidence;
  assert.match(await kernel.beforeFinish({ answer: 'done' }), /rejected/);
  accept = true;
  assert.equal(await kernel.beforeFinish({ answer: 'done' }), null);
  assert.equal(kernel.status.state, 'submitted');
  assert.equal('officialSuccess' in kernel.status, false);
});

test('local checkpoint contains immutable task and structured state without a model call', async () => {
  const script = scripted({ planner: planner() });
  const kernel = new ExplorationKernel({ task: 'preserve this exact task', complete: script.complete });
  await kernel.beforeStep();
  const before = script.calls.length;
  const checkpoint = JSON.parse(kernel.checkpoint());
  assert.equal(checkpoint.originalTask, 'preserve this exact task');
  assert.ok(checkpoint.memory.route);
  assert.equal(script.calls.length, before);
});

test('semantic state restores routes, experiment cache, artifacts and evidence references', async () => {
  const script = scripted({ planner: planner() });
  const first = new ExplorationKernel({ task: 'fix', complete: script.complete });
  await first.beforeStep();
  first.admit({ id: 'w', tool: 'edit', args: { path: '/app/a.py' }, cwd: '/app' });
  first.observe({ id: 'w', tool: 'edit', args: { path: '/app/a.py' }, cwd: '/app', text: 'updated', exitCode: 0 });
  first.admit({ id: 't', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' });
  first.observe({ id: 't', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app', text: '1 failed', exitCode: 1 });
  const restored = new ExplorationKernel({ task: 'fix', workflow: first.workflow, complete: script.complete, vault: first.vault,
    sieve: new (await import('../src/filter.mjs')).TerminalSieve({ vault: first.vault }), state: first.snapshot() });
  assert.equal(restored.epoch, first.epoch);
  assert.equal(restored.hypotheses.active().id, first.hypotheses.active().id);
  assert.deepEqual(restored.artifacts.list(), first.artifacts.list());
  assert.equal(restored.recent.at(-1).evidence, first.recent.at(-1).evidence);
  assert.equal(restored.admit({ id: 't2', tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app' }).allow, true);
});
