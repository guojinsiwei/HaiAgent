import assert from 'node:assert/strict';
import test from 'node:test';
import {beforeOutcome, observeOutcome} from '../src/outcome-recovery.mjs';

const scope = 'sha256:workspace-A';
const command = 'node inspect.cjs --input records5';
const proposal = (cmd = command, extra = {}) => ({name: 'bash', arguments: {command: cmd, ...extra}});
const receipt = (id, cmd = command, extra = {}) => ({
  id, command: cmd, tool: 'bash', executed: true, complete: true,
  before: scope, after: scope, exitCode: 0, stdout: '5 records', stderr: '',
  arguments: {command: cmd}, ...extra,
});
function threeReceipts() {
  const state = {};
  for (const id of ['E1', 'E2', 'E3']) observeOutcome(state, receipt(id));
  return state;
}

test('one deferral per incident survives a JSON checkpoint', () => {
  let state = threeReceipts();
  assert.deepEqual(state.pendingNotice.evidence_ids, ['E1', 'E2', 'E3']);
  assert.equal(beforeOutcome(state, proposal(), scope)?.reason, 'unchanged_result_retry');
  state = JSON.parse(JSON.stringify(state));
  assert.equal(beforeOutcome(state, proposal(), scope), null);
  assert.equal(observeOutcome(state, receipt('E4')), null);
  assert.equal(beforeOutcome(state, proposal(), scope), null);
});

test('changed workspace, inputs, options, and native edits remain actionable', () => {
  const state = threeReceipts();
  assert.equal(beforeOutcome(state, proposal(), 'sha256:workspace-B'), null);
  assert.equal(beforeOutcome(state, proposal(command.replace('records5', 'records6')), scope), null);
  assert.equal(beforeOutcome(state, proposal(command, {timeout: 120}), scope), null);
  assert.equal(beforeOutcome(state, {name: 'edit', arguments: {}}, scope), null);
  assert.equal(state.run.deferred, false);
});

test('success, asynchronous work, unknown scope and dynamic observation clear the incident', () => {
  for (const [cmd, extra, passed] of [
    [command, {checkStatus: 'public_check_passed'}], [command, {}, true],
    [command, {jobStage: 'final'}], [command, {complete: false}],
    [command, {before: 'unknown', after: 'unknown'}],
    [command, {after: 'sha256:workspace-B'}],
    [command, {observedTargets: ['@external-state']}],
    ['curl http://example.invalid'], [command, {stdout: ''}],
  ]) {
    const state = threeReceipts();
    observeOutcome(state, receipt('E4', cmd, extra), {passed});
    assert.equal(state.run, undefined);
    assert.equal(state.pendingNotice, undefined);
    assert.equal(beforeOutcome(state, proposal(), scope), null);
  }
});

test('a changed output hash starts fresh even with identical projected text', () => {
  const state = threeReceipts();
  observeOutcome(state, receipt('E4', command, {rawHashes: {stdout: 'new-full-output', stderr: 'empty'}}));
  assert.equal(state.run.count, 1);
  assert.equal(state.pendingNotice, undefined);
  assert.equal(beforeOutcome(state, proposal(), scope), null);
});
