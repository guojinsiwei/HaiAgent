import test from 'node:test';
import assert from 'node:assert/strict';
import {checkerEntryTarget,checkerUnavailable} from '../src/submission-review.mjs';

const task = 'Write /app/report.txt containing the converted model.';
const missingPython = path => `python3: can't open file '${path}': [Errno 2] No such file or directory`;
const missingNode = path => `Error: Cannot find module '${path}'`;
function receipt(command, stderr, workdir) {
  return {
    command: {command, workdir}, stderr, observation_complete:true,
    execution_identity:{exact_command:true}, command_execution:'failed'
  };
}

test('a literal cd and interpreter identify the exact missing checker entry point', () => {
  const result = receipt('cd -- "model review" && python3.11 ./check.py', missingPython('/app/model review/check.py'));
  assert.equal(checkerUnavailable(result, task, '/app'), true);
  assert.equal(checkerUnavailable(result, 'Deliver model review/check.py.', '/app'), false);
  assert.equal(checkerUnavailable(result, 'Deliver /app/src/check.py.', '/app'), true);
  assert.equal(checkerEntryTarget(result,'/app'),'model review/check.py');
  const other = {...result, stderr:missingPython('/app/other/check.py')};
  assert.equal(checkerUnavailable(other, task, '/app'), false);
});

test('direct invocation uses the native workdir and handles Windows checkout paths', () => {
  const command = 'node ./check.cjs';
  assert.equal(checkerUnavailable(receipt(command, missingNode('/workspace/tests/check.cjs'), 'tests'), task, '/workspace'), true);
  assert.equal(checkerUnavailable(receipt(command, missingNode('C:\\workspace\\check.cjs')), task, 'C:\\workspace'), true);
  assert.equal(checkerUnavailable(receipt(command, missingNode('/other/check.cjs')), task), false);
});

test('a checker with a missing input or module retains the original failed observation', () => {
  const readsInput = receipt('cd /app && python3 check.py', "FileNotFoundError: [Errno 2] No such file or directory: '/app/input.csv'");
  assert.equal(checkerUnavailable(readsInput, task, '/'), false);
  const internal = receipt('node check.cjs', missingNode('/app/library/check.cjs')+'\nRequire stack:\n- /app/check.cjs');
  assert.equal(checkerUnavailable(internal, task, '/app'), false);
  const failedImport = receipt('python3 -m check', 'ModuleNotFoundError: No module named check');
  assert.equal(checkerUnavailable(failedImport, task, '/app'), false);
});

test('complex shell commands are not attributed to the hypothetical checker', () => {
  for (const command of ['cd "$MODEL" && python3 check.py', 'cd /app && python3 check.py && echo done',
    'cd /app || python3 check.py', 'python3 check.py | cat']) {
    assert.equal(checkerUnavailable(receipt(command,missingPython('/app/check.py')), task, '/app'), false, command);
  }
});
