import test from 'node:test';
import assert from 'node:assert/strict';
import {deliveryPaths,progressView} from '../src/progress.mjs';

for(const task of ['Do not save intermediates.bin; write model.bin.','Read optional /app/reference.pt if available, then save /app/model.bin.'])test(`delivery clauses do not invent an output: ${task}`,()=>{
  assert.deepEqual(deliveryPaths(task),['model.bin']);
  const state={taskGoal:task,usage:{requests:0,tools:0},startedAt:Date.now()};
  progressView(state,{}, {'model.bin':'file:actual-model','intermediates.bin':'missing','reference.pt':'missing'});
  assert.deepEqual(state.delivery.missing,[]);assert.deepEqual(state.delivery.unverified,[]);
});
test('delivery clauses retain all explicitly requested outputs and omit input operands',()=>{
  assert.deepEqual(deliveryPaths('Save both model.bin and weights.pt.'),['model.bin','weights.pt']);
  assert.deepEqual(deliveryPaths('Save model.bin and save weights.pt.'),['model.bin','weights.pt']);
  assert.deepEqual(deliveryPaths('Generate model.bin from input.pt and write report.json using source.csv.'),['model.bin','report.json']);
  assert.deepEqual(deliveryPaths('Required outputs:\n- model.bin\n- weights.pt\nInputs:\n- source.csv'),['model.bin','weights.pt']);
});
