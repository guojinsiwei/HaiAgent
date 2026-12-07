import test from 'node:test';
import assert from 'node:assert/strict';
import { GoalLedger, ArtifactLedger, HypothesisLedger } from '../src/memory.mjs';

test('goal revisions are transactional and original obligation is immutable', () => {
  const goals = new GoalLedger('Implement all requirements');
  assert.throws(() => goals.revise([
    { op: 'add', parent: 'G0', text: 'A', requires: [] },
    { op: 'dependencies', id: 'missing', requires: [] }
  ]), /invalid goal dependencies/);
  assert.equal(goals.list().length, 1);
  assert.throws(() => goals.revise([{ op: 'status', id: 'G0', status: 'blocked', evidence: [] }]), /invalid goal status target/);
  assert.equal(goals.get('G0').text, 'Implement all requirements');
});

test('goal completion requires real evidence and dependency changes invalidate completion', () => {
  const goals = new GoalLedger('root');
  goals.revise([{ op: 'add', parent: 'G0', text: 'write code', requires: [] }]);
  goals.revise([{ op: 'add', parent: 'G0', text: 'run tests', requires: ['G1'] }]);
  goals.revise([{ op: 'add', parent: 'G0', text: 'document behavior', requires: [] }]);
  assert.throws(() => goals.revise([{ op: 'status', id: 'G1', status: 'done', evidence: [] }]), /requires evidence/);
  goals.revise([{ op: 'status', id: 'G1', status: 'done', evidence: ['ev-a'] }], id => id === 'ev-a');
  goals.revise([{ op: 'status', id: 'G2', status: 'done', evidence: ['ev-b'] }], id => ['ev-a', 'ev-b'].includes(id));
  goals.revise([{ op: 'dependencies', id: 'G1', requires: ['G3'] }]);
  assert.equal(goals.get('G1').status, 'pending');
  assert.equal(goals.get('G2').status, 'pending');
});

test('artifact versions make legitimate repeated experiments distinguishable', () => {
  const artifacts = new ArtifactLedger();
  const hypotheses = new HypothesisLedger();
  const world0 = artifacts.worldKey();
  hypotheses.record({ action: 'A', world: world0, evidence: 'ev-1', informative: true });
  assert.equal(hypotheses.admit('A', world0, { maxRepeats: 1 }).allow, false);
  artifacts.noteCandidate(['src/a.py'], 'ev-write');
  const world1 = artifacts.worldKey();
  assert.notEqual(world0, world1);
  assert.equal(hypotheses.admit('A', world1, { maxRepeats: 1 }).allow, true);
});

test('identical mutation fingerprint does not manufacture a new artifact world', () => {
  const artifacts = new ArtifactLedger();
  artifacts.noteCandidate(['/tmp/probe.py'], 'ev-1', 'same-write');
  const world = artifacts.worldKey();
  assert.deepEqual(artifacts.noteCandidate(['/tmp/probe.py'], 'ev-2', 'same-write'), []);
  assert.equal(artifacts.worldKey(), world);
  artifacts.noteCandidate(['/tmp/probe.py'], 'ev-3', 'changed-write');
  assert.notEqual(artifacts.worldKey(), world);
});

test('new routes supersede old routes without deleting their evidence', () => {
  const hypotheses = new HypothesisLedger();
  const first = hypotheses.open({ obligation: 'G0', claim: 'parser bug', discriminatingTest: 'unit test', expected: 'trace' });
  hypotheses.record({ action: 'A', world: 'W', evidence: 'ev-a', informative: true });
  const second = hypotheses.open({ obligation: 'G0', claim: 'schema bug', discriminatingTest: 'schema check', expected: 'field mismatch' });
  assert.equal(hypotheses.routes().find(route => route.id === first.id).status, 'superseded');
  assert.deepEqual(hypotheses.routes().find(route => route.id === first.id).observations, ['ev-a']);
  assert.equal(hypotheses.active().id, second.id);
});
