import {test} from 'node:test';
import assert from 'node:assert/strict';
import {baselineView} from './baseline.mjs';
import {projectEvidenceIndex} from './vendor/evidence-delivery.mjs';
import {createWireDelivery,decodeFrame,wireRow} from './wire.mjs';

const receipt = (n,fields={}) => ({id:'E'+n,tool:'read',stdout:'data-'+n,stderr:'',
  category:'read',...fields});
const index = rows => projectEvidenceIndex({evidence:rows.map(baselineView).slice(-6)}).evidence;

test('decode each frame to the frozen metadata index and the complete displayed body',() => {
  const delivery=createWireDelivery(), rows=[];
  let state;
  for (let i=1;i<=18;i++) {
    const original=receipt(i,{command:i%3===0 ? 'a'.repeat(700) : undefined,
      tool:i%2?'read':'bash',stdout:i%3?'行\n'+i+'\\\u001b[31m红\u001b[0m':'',
      stderr:i%7?'':'warning',exitCode:i%5===0?127:null,complete:i%3?null:i%2===0});
    rows.push(original);
    const text=delivery.observe([original]);
    state=decodeFrame(text,state);
    assert.deepEqual(state.index,index(rows));
    assert.deepEqual(state.additions,[baselineView(original)]);
    assert.deepEqual(Object.keys(JSON.parse(text)).sort(),(i===1 ?
      ['schema','usage','index','rows'] : ['after','rows']).sort());
    assert.equal(JSON.parse(text).rows[0].view,undefined);
  }
});

test('projected streams keep canonical index, stderr, recall, and exact fallback contents',() => {
  const delivery=createWireDelivery({project:v=>({stdout:v.stdout.slice(0,7)})});
  const raw=receipt(1,{category:'check',exitCode:0,complete:false,stdout:'unique result '.repeat(300),
    stderr:'quote " a\n{"rows":[]} \u0000'});
  const decoded=decodeFrame(delivery.observe([raw]));
  assert.deepEqual(decoded.index,index([raw]));
  assert.equal(decoded.additions[0].stdout,baselineView(raw).stdout.slice(0,7));
  assert.equal(decoded.additions[0].stderr,baselineView(raw).stderr);
  let offset=0, body='';
  while (offset!==null) {
    const page=delivery.recall('E1',offset,83);
    body+=page.text; offset=page.next_offset;
  }
  assert.equal(JSON.parse(body).stdout,raw.stdout);
  assert.equal(JSON.parse(body).stderr,raw.stderr);
});

test('training prices the actual emitted row including a changed display hash',() => {
  const raw=receipt(1,{exitCode:0,complete:true,stdout:'a long observation'});
  for (const stdout of [raw.stdout,'a']) {
    const view=baselineView(raw), projected={stdout,stderr:view.stderr};
    const frame=JSON.parse(createWireDelivery({project:() => projected}).observe([raw]));
    assert.deepEqual(wireRow(view,projected),frame.rows[0]);
    assert.equal(Object.hasOwn(frame.rows[0],'view'),stdout !== raw.stdout);
  }
});

test('send rollback, duplicate receipt, reset, and out-of-order receipt do not corrupt ledger',() => {
  const delivery=createWireDelivery(), a=receipt(1);
  assert.equal(delivery.observe([]),'');
  const one=delivery.prepare([a]);
  assert.throws(()=>delivery.resetContext(),/pending/);
  assert.throws(()=>delivery.recall('E1'),/Unknown/);
  one.discard();
  const retry=delivery.prepare([a]);
  assert.equal(retry.text,one.text);
  one.commit();
  retry.commit();
  assert.equal(delivery.observe([a]),'');
  assert.throws(()=>delivery.observe([receipt(9),receipt(7)]),/increase/);
  assert.throws(()=>delivery.recall('E9'),/Unknown/);
  assert.throws(()=>delivery.observe([receipt(1,{stdout:'conflict'})]),/Conflicting/);
  delivery.resetContext();
  const anchor=delivery.prepare([]);
  assert.deepEqual(decodeFrame(anchor.text).index,index([a]));
  anchor.discard();
  const two=delivery.observe([receipt(3)]);
  assert.deepEqual(decodeFrame(two).index,index([a,receipt(3)]));
  const three=delivery.observe([receipt(6)]);
  assert.throws(()=>decodeFrame(three),/predecessor/);
  assert.throws(()=>decodeFrame(three,decodeFrame(retry.text)),/predecessor/);
});

test('large batches display every addition once including immediately following context loss',() => {
  const delivery=createWireDelivery();
  const rows=Array.from({length:43},(_,i)=>receipt(i+1));
  let state=decodeFrame(delivery.observe(rows.slice(0,26)));
  assert.deepEqual(state.additions,rows.slice(0,26).map(baselineView));
  assert.deepEqual(state.index,index(rows.slice(0,26)));
  delivery.resetContext();
  let text=delivery.observe(rows.slice(26,29));
  assert.deepEqual(JSON.parse(text).index.map(r=>r.id),['E24','E25','E26']);
  assert.deepEqual(decodeFrame(text).index,index(rows.slice(0,29)));
  delivery.resetContext();
  text=delivery.observe(rows.slice(29));
  assert.deepEqual(JSON.parse(text).index,[]);
  assert.deepEqual(decodeFrame(text).additions,rows.slice(29).map(baselineView));
  assert.deepEqual(decodeFrame(text).index,index(rows));
  assert.equal(JSON.parse(delivery.recall('E2').text).id,'E2');
});
