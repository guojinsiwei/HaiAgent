import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {deliveryPaths,progressView} from '../src/progress.mjs';
import {submissionPaths,submissionIdentity} from '../src/submission-review.mjs';

const {task}=JSON.parse(readFileSync(new URL('fixtures/sparql-public-task.json',import.meta.url)));
test('the archived public query destination has the same identity during work and submission',()=>{
  assert.deepEqual(deliveryPaths(task,'/app'),['solution.sparql']);
  assert.deepEqual(submissionPaths(task,'/app'),['solution.sparql']);
  const state={taskGoal:task,usage:{requests:60,tools:1},dependencies:{'solution.sparql':'file:first'}};
  progressView(state,{maxRequests:100},state.dependencies,'/app');
  const initial=submissionIdentity(state,[],null);
  state.scope='sha256:scratch-change';
  state.dependencies['probe.py']='file:other';
  assert.equal(submissionIdentity(state,[],null),initial);
  state.dependencies['solution.sparql']='file:changed';
  assert.notEqual(submissionIdentity(state,[],null),initial);
});

test('literal destinations exclude input operands, prohibitions, examples and out-of-root paths',()=>{
  for(const [instruction,expected] of [
    ['Write the contents of /app/input.tsv to `/app/output.custom`.',['output.custom']],
    ['Save `/app/bin/tool` using /app/input.txt.',['bin/tool']],
    ['Save `/app/new report.txt`.',['new report.txt']],
    ['Save both /app/table.rows and /app/map.data using /app/input.txt.',['table.rows','map.data']],
    ["Write me data.comp that's compressed such that running cat data.comp | /app/decomp gives exactly data.txt.",['data.comp']],
    ['Write a c program image.c that I can run and compile.', ['image.c']],
    ['Call your implementation Example and put it in a file called `/app/example.py` so it can be imported.', ['example.py']],
    ['Sample 10k points and save the result to\n   /app/final.csv with the original column names:', ['final.csv']],
    ['Save the result to /app/table.rows after reading /app/data.csv.',['table.rows']],
    ['Do not save /app/tmp.custom. Save your table to /app/model.custom.',['model.custom']],
    ['Example: Save the results to /app/sample.custom.\nRead /app/source.custom.',[]],
    ['Optionally write /app/debug.custom.\n# Usage\nSave the output to /app/demo.custom.',[]],
    ['Write your output to /app/../escape.custom.\nSave the report to `/app/.git/config`.\nWrite /outside/t.custom.',[]],
  ]) assert.deepEqual(deliveryPaths(instruction,'/app'),expected,instruction);
});

test('delivery is prioritized only for confirmed missing targets in existing consolidation phases',()=>{
  const state={taskGoal:task,usage:{requests:59,tools:0}}, config={maxRequests:100};
  const run=hash=>progressView(state,config,{'solution.sparql':hash},'/app');
  run('missing'); assert.deepEqual(state.delivery.missing,['solution.sparql']);assert.equal(state.delivery.next_step,undefined);
  state.usage.requests=60;
  run('missing');assert.match(state.delivery.next_step,/public interface/);
  state.usage.requests=85;
  run('missing');assert.match(state.delivery.next_step,/public interface/);
  run('unknown');assert.deepEqual(state.delivery.unverified,['solution.sparql']);assert.equal(state.delivery.next_step,undefined);
  run('file:known');assert.deepEqual(state.delivery.missing,[]);assert.equal(state.delivery.next_step,undefined);
});
