import assert from 'node:assert/strict';
import test from 'node:test';
import {attachComparison,noteComparisonDispatch,observeComparison,validProbe} from '../src/workflow-followup.mjs';

const probe = {tool:'read',arguments:{file_path:'table.csv',offset:1}};
const comparison = {choice:0,check:'Read the first record',continue_if:'Header present',
  switch_if:'Header absent',assessment:'unresolved',evidence_ids:[],probe};
const call = {name:'read',callId:'first',turn:5,arguments:probe.arguments};
const row = {id:'E4',semanticRoute:'D2',tool:'read',callId:'first',turn:5,executed:true,complete:true};

test('only a check dispatched after selection can trigger one review, including after checkpoint reload', () => {
  const route = {id:'D2'};
  attachComparison(route, [], comparison);
  assert.equal(observeComparison(route,row),null);
  noteComparisonDispatch(route,{...call,arguments:{...probe.arguments,offset:12}});
  assert.equal(observeComparison(route,row),null);
  noteComparisonDispatch(route,call);
  const saved = JSON.parse(JSON.stringify(route));
  assert.equal(observeComparison(saved,{...row,jobStage:'started'}),null);
  assert.equal(observeComparison(saved,{...row,turn:6}),null);
  assert.equal(observeComparison(saved,{...row,semanticRoute:'D3'}),null);
  assert.deepEqual(observeComparison(saved,row),{evidenceId:'E4',routeId:'D2'});
  assert.equal(observeComparison(saved,row),null);
});

test('incomplete and rejected tools leave the prediction undecided', () => {
  for (const detail of [{complete:false},{nativeToolError:true},{timedOut:true}]) {
    const route = {id:'D2'};
    attachComparison(route,[],comparison);
    noteComparisonDispatch(route,call);
    assert.equal(observeComparison(route,{...row,...detail}),null);
    assert.equal(route.delta2Comparison.receipt,null);
  }
  for (const p of [{tool:'edit',arguments:{file_path:'x'}},{tool:'read',arguments:{}},
    {tool:'toString',arguments:{pattern:'x'}},{...probe,execute:true}]) assert.equal(validProbe(p),false);
});
