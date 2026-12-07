import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { TerminalSieve, EvidenceVault, canonicalCommand, actionIdentity, mutatesWorkspace } from '../src/filter.mjs';

test('terminal sieve keeps raw evidence and emits a small structured frame', () => {
  const vault = new EvidenceVault();
  const sieve = new TerminalSieve({ vault, previewChars: 256 });
  const raw = `${'noise\n'.repeat(1000)}tests/test_x.py:8: AssertionError\n2 passed, 1 failed in 0.5s\nserver at localhost:8080`;
  const frame = sieve.observe({ tool: 'bash', args: { command: 'pytest -q' }, cwd: '/app', text: raw, exitCode: 1 });
  assert.equal(frame.facts.outcome, 'error');
  assert.equal(frame.facts.tests.passed, 2);
  assert.equal(frame.facts.tests.failed, 1);
  assert.ok(frame.facts.errors.some(line => line.includes('AssertionError')));
  assert.deepEqual(frame.facts.endpoints, ['localhost:8080']);
  assert.match(sieve.render(frame), /full output/);
  assert.match(vault.read(frame.evidence, { start: 1001, count: 3 }), /AssertionError/);
  assert.ok(Buffer.byteLength(sieve.render(frame)) < Buffer.byteLength(raw));
});

test('diagnostic wrappers collapse but information-changing pipelines remain distinct', () => {
  assert.equal(canonicalCommand('python solve.py 2>&1 | cat'), 'python solve.py');
  assert.equal(actionIdentity('bash', { command: 'python solve.py' }), actionIdentity('bash', { command: 'python solve.py 2>&1 | cat' }));
  assert.notEqual(actionIdentity('bash', { command: 'cat a.log | head -20' }), actionIdentity('bash', { command: 'cat a.log | grep ERROR' }));
  assert.equal(actionIdentity('bash', { command: '/usr/bin/time -p python solve.py > /tmp/timing-1' }), actionIdentity('bash', { command: 'timeout 30s python solve.py > /tmp/timing-2' }));
});

test('filter redacts common credentials before storage and detects mutations', () => {
  const vault = new EvidenceVault();
  const frame = new TerminalSieve({ vault }).observe({ tool: 'bash', args: { command: "printf x > result.txt" }, text: 'api_key=super-secret' });
  assert.doesNotMatch(vault.read(frame.evidence), /super-secret/);
  assert.match(vault.read(frame.evidence), /\[REDACTED\]/);
  assert.equal(mutatesWorkspace('bash', { command: 'printf x > result.txt' }), true);
  assert.equal(mutatesWorkspace('bash', { command: 'pytest -q' }), false);
});

test('evidence ranges are bounded and unknown references fail closed', () => {
  const vault = new EvidenceVault();
  const id = vault.put('a\nb\nc');
  assert.equal(vault.read(id, { start: 2, count: 2 }), '2: b\n3: c');
  assert.throws(() => vault.read('ev-missing'), /unknown evidence/);
  assert.throws(() => vault.read(id, { count: 201 }), /count/);
});

test('content-addressed evidence survives a fresh vault instance', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'thld-evidence-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const id = new EvidenceVault({ directory }).put('durable\nreceipt', { tool: 'bash' });
  const recovered = new EvidenceVault({ directory });
  assert.equal(recovered.has(id), true);
  assert.equal(recovered.read(id), '1: durable\n2: receipt');
  assert.equal(recovered.metadata(id).tool, 'bash');
});
