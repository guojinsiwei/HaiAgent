import assert from 'node:assert/strict';
import test from 'node:test';
import {transitionCoverage} from '../src/transition-coverage.mjs';

test('async interruption checks distinguish entering cleanup from completing its effect',()=>{
  const clause="Sometimes I cancel runs via keyboard interrupt but I want the tasks' cleanup code to still run.";
  const result=transitionCoverage('Build an async runner with max_concurrent jobs. '+clause);
  assert.equal(result.public_requirement,clause);
  assert.match(result.probe,/waiting at the public concurrency limit/);
  assert.match(result.probe,/only after it resumes/);
  assert.match(result.observation,/identities of started jobs/);
});

test('a different callback API can require asynchronous teardown without a concurrency cap',()=>{
  const result=transitionCoverage('Build an asynchronous consumer. On cancellation complete the teardown before exiting.');
  assert.ok(result);
  assert.doesNotMatch(result.probe,/concurrency limit/);
});

test('ordinary tasks, unrelated cleanup, examples and waived obligations get no extra review',()=>{
  for(const task of [
    'Cancel this job and run cleanup.',
    'Cancel stale asynchronous jobs. Clean up the project directory on startup.',
    'Implement an async runner. On interrupt, skip cleanup.',
    'Implement an async runner. On interrupt cleanup is not required.',
    'Implement an async runner.\n# Example\nOn interrupt, perform cleanup.\n# Requirements\nReturn the job ID.'
  ])assert.equal(transitionCoverage(task),null);
});
