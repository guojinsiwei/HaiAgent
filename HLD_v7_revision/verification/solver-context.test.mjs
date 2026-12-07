import assert from 'node:assert/strict';
import test from 'node:test';
import {solverUpdate} from '../src/solver-context.mjs';

const decode = update => JSON.parse(update.text.slice(update.text.indexOf('\n') + 1));

test('normal Solver steps omit native output, while compaction and session restore recover the latest context', () => {
  let route = {id:'D1', hypothesis:'The saved result is missing a record'};
  let gaps = [{id:'Gap-1', detail:'Reopen the saved file', next_step:'Check the final count'}];
  const task = {
    state:{notices:[], evidence:{}, evidenceNext:1, advice:'Check the saved copy'},
    panel:() => ({result:{}}),
    planner:{view:() => ({active_route:route, phase:'executing'})},
    goals:{view:() => ({goals:[]})},
    completion:{open:() => gaps},
  };
  const initial = solverUpdate(task, {}, 1);
  const output = 'native tool stream '.repeat(1000);
  for (let n = 1; n <= 6; n++) {
    const id = 'E'+n;
    task.state.evidence[id] = {id, tool:'bash', command:'inspect record '+n, exitCode:0,
      complete:true, stdout:output, stderr:'notice from process'};
  }
  task.state.evidenceNext = 7;
  const delta = solverUpdate(task, {}, 1, initial.state);
  const observations = decode(delta).observations;
  assert.equal(observations.at(-1).id, 'E6');
  assert.ok(observations.every(r => !('stdout' in r) && !('stderr' in r)));
  assert.ok(!delta.text.includes('native tool stream'));
  assert.equal(solverUpdate(task, {}, 1, delta.state).text, null);

  const compacted = solverUpdate(task, {}, 2, delta.state);
  const restored = solverUpdate(task, {}, 2);
  assert.deepEqual(decode(restored), decode(compacted));
  const view = decode(compacted);
  assert.deepEqual(view.route, route);
  assert.deepEqual(view.gaps, gaps);
  assert.deepEqual(view.observations.map(r => r.id), ['E2','E3','E4','E5','E6']);
  for (const r of view.observations) {
    assert.ok(r.stdout && output.startsWith(r.stdout) && r.stdout.length < output.length);
    assert.equal(r.stderr,'notice from process');
  }

  route = undefined;
  gaps = [];
  delete task.state.advice;
  const cleared = solverUpdate(task, {}, 2, compacted.state);
  assert.deepEqual(decode(cleared), {route:null, gaps:[], advice:null});
  assert.equal(solverUpdate(task, {}, 2, cleared.state).text, null);
});
