import assert from 'node:assert/strict';
import test from 'node:test';
import {compactDeliveredEvent,indexNativeReceipts} from '../src/receipt-history.mjs';

const call = (seq, name = 'read', args = '{}') => ({
  type:'tool/call', seq, data:{callId:'reused', turn:1, step:2, name, arguments:args}
});
const result = {type:'tool/result', seq:12, data:{turn:1,step:2,message:{
  role:'tool',toolCallId:'reused',content:[{type:'text',text:'receipt body '.repeat(70)}]
}}};
const row = (id,turn) => ({id,turn,tool:'read',callId:'reused',rawRef:'native DSH call reused'});
const always = () => true;

test('a reused provider call ID cannot return the receipt from another invocation', () => {
  const archive = indexNativeReceipts([row('E1',2),row('E8',11)]);
  const bind = (c,r=result,lookup=always) => compactDeliveredEvent(r,c,archive,lookup);
  assert.match(bind(call(10)).content[0].text, /"E8"/);
  assert.equal(bind(call(11)), null);
  assert.equal(bind(call(10,'write')), null);
  assert.equal(bind(call(10),result,() => false), null);
  assert.equal(bind(null), null);
  assert.equal(compactDeliveredEvent(result,call(10),indexNativeReceipts([row('E8',11),row('E9',12)]),always), null);
});

test('only successful, retrievable evidence pages can be replaced with an exact page pointer', () => {
  const read = (args, r=result, lookup=always) => compactDeliveredEvent(r,call(10,'kz_history',JSON.stringify(args)),new Map(),lookup);
  assert.match(read({id:'E7',offset:8000}).content[0].text, /"id":"E7","offset":8000/);
  assert.match(read({id:'E7'}).content[0].text, /"offset":0/);
  for (const args of [{id:'context'}, {query:'x'}, {id:'E7',turn:1}, {id:'M5'}, {id:'E7',offset:-1}])
    assert.equal(read(args), null);
  assert.equal(read({id:'E7'},result,() => false), null);
  const failure = {...result,data:{...result.data,message:{...result.data.message,isError:true}}};
  assert.equal(read({id:'E7'},failure), null);
});
