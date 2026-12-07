import test from 'node:test';
import assert from 'node:assert/strict';
import { Workflow, DEFAULT_POLICY } from '../src/policy.mjs';

test('default workflow is valid, stable and finishes through independent critic', () => {
  const a = new Workflow(DEFAULT_POLICY), b = new Workflow(structuredClone(DEFAULT_POLICY));
  assert.equal(a.identity, b.identity);
  assert.deepEqual(a.path('finish'), ['critic']);
  assert.throws(() => { a.spec.signals.noInformation = 99; }, TypeError);
});

test('workflow rejects permission-like extra fields and unsafe finish routes', () => {
  const extra = structuredClone(DEFAULT_POLICY); extra.tools = ['bash'];
  assert.throws(() => new Workflow(extra), /workflow fields/);
  const finish = structuredClone(DEFAULT_POLICY); finish.roles.finish = ['planner', 'critic'];
  assert.throws(() => new Workflow(finish), /finish/);
  const cycle = structuredClone(DEFAULT_POLICY); cycle.roles.advance = ['monitor'];
  assert.throws(() => new Workflow(cycle), /end with solver/);
});
