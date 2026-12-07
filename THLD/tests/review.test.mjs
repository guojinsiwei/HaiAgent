import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { Controller } from '../src/core.mjs';
import { defaultPolicy } from '../src/policy.mjs';

// Retain v1 protocol compatibility fixtures; v2 has separate integration coverage.
const legacyPolicy = () => ({...defaultPolicy(),version:1});

const plan = JSON.stringify({ route: 'Run the task checks and inspect their results.', checks: ['All required checks pass.'] });
async function controller(critic, policy = legacyPolicy()) {
  const directory = await mkdtemp(join(tmpdir(), 'thld-review-'));
  const calls = [];
  const instance = new Controller({ task: 'Implement the requested behavior and pass its checks.', directory, policy,
    complete: async input => {
      calls.push(input);
      return input.role === 'critic' ? critic(input) : plan;
    } });
  await instance.beforeStep();
  return { instance, calls };
}

test('solver panel contains only current state and evidence index, without replaying tool output', async () => {
  const { instance: c } = await controller(() => '{}');
  const marker = 'UNIQUE_LONG_EXECUTION_OUTPUT_971';
  const output = await c.observe({ id: 'run', tool: 'bash', args: { command: 'test' }, text: marker, exitCode: 0 });
  assert.match(output, new RegExp(marker));
  assert.doesNotMatch(c.panel(), new RegExp(marker));
  assert.doesNotMatch(c.panel(), new RegExp(JSON.parse(output).id));
  assert.match(c.context().text, new RegExp(marker));
});

test('a retrieved raw page omitted from the initial preview is supplied to the auxiliary critic', async () => {
  const policy = legacyPolicy();
  policy.filter.maxChars = 1000;
  let id;
  const hidden = 'UNIQUE_MIDDLE_VALUE_286';
  const { instance: c, calls } = await controller(() => JSON.stringify({ complete: true, evidence: [id],
    reason: 'The retrieved check shows the requested value.' }), policy);
  const lines = Array.from({ length: 120 }, (_, i) => `ordinary line ${i}: ` + 'x'.repeat(50));
  lines[60] = hidden;
  const preview = await c.observe({ id: 'run', tool: 'bash', args: { command: 'test' }, text: lines.join('\n'), exitCode: 0 });
  id = JSON.parse(preview).id;
  assert.doesNotMatch(preview, new RegExp(hidden));
  assert.match(await c.readEvidence(id, { start: 61, count: 1 }), new RegExp(hidden));
  assert.equal(await c.beforeFinish(), null);
  const input = JSON.parse(calls.findLast(call => call.role === 'critic').prompt);
  assert.match(input.context, new RegExp(hidden));
  assert.match(input.context, /"untrusted":true/);
  assert.equal(input.originalTask, c.task);
  assert.doesNotMatch(c.panel(), new RegExp(hidden));
});

for (const [label, metadata] of [
  ['failed command', { exitCode: 1 }],
  ['timed out command', { exitCode: 0, timedOut: true }],
  ['tool execution error', { exitCode: 0, isError: true }],
  ['unknown execution status', { exitCode: null }],
]) {
  test(`critic cannot complete using only ${label} evidence`, async () => {
    let id;
    const { instance: c } = await controller(() => JSON.stringify({ complete: true, evidence: [id], reason: 'All done.' }));
    id = JSON.parse(await c.observe({ id: 'bad-check', tool: 'bash', args: { command: 'test' },
      text: 'Actual test result', ...metadata })).id;
    assert.notEqual(await c.beforeFinish(), null);
    assert.notEqual(c.status.state, 'completed');
    assert.notEqual(c.status.state, 'completed_with_protocol_errors');
  });
}

test('same raw text from a newly failed command cannot borrow an older successful execution status', async () => {
  let id;
  const { instance: c } = await controller(() => JSON.stringify({ complete: true, evidence: [id], reason: 'Looks complete.' }));
  id = JSON.parse(await c.observe({ id: 'old', tool: 'bash', args: { command: 'check before edit' },
    text: 'check output', exitCode: 0 })).id;
  await c.observe({ id: 'new', tool: 'bash', args: { command: 'check after edit' }, text: 'check output', exitCode: 1 });
  assert.notEqual(await c.beforeFinish(), null);
  assert.notEqual(c.status.state, 'completed');
});
