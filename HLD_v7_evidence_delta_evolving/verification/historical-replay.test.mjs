import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

test('the pinned HLD training and held-out journals reproduce the emitted candidate and its historical exposure', () => {
  const entry = fileURLToPath(new URL('./historical-replay.mjs',import.meta.url));
  const actual = JSON.parse(execFileSync(process.execPath,[entry],{encoding:'utf8'}));
  const recorded = JSON.parse(readFileSync(new URL('./historical-replay-report.json', import.meta.url),'utf8'));
  assert.deepEqual(actual,recorded);
  const policy = JSON.parse(readFileSync(new URL('./example/candidate-' + actual.candidateId + '.json',import.meta.url),'utf8'));
  assert.equal(policy.stage,'candidate');
  assert.deepEqual(policy.rules,actual.rules);
});
