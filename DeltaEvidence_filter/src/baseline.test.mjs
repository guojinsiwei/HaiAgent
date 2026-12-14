import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {createDelivery, baselineView} from './baseline.mjs';
import {evidenceMessage} from './vendor/evidence-delivery.mjs';

const make = n => ({
  id:'E'+n, tool:'bash', category:'test', stdout:'a successful check number '+n+'\n',
  stderr:'', exitCode:0, complete:true,
});

test('vendored panel and projection functions match their source pins',() => {
  const files = {
    'panel-updates':'227b33605b366552887edde4bffa9454f30583b9925c6c99fa61baf86321dc7b',
    'evidence-delivery':'67438fdb7bd15f77150eb318afacd8b4307daddc8a0f2928cf317e0c3e5a205f',
    'terminal':'433735399299dca651a35647bce49ec02ccd3b38f46b661336d610c9bc757fb0',
  };
  for (const [name,pin] of Object.entries(files)) {
    const data = readFileSync(new URL('./vendor/'+name+'.mjs',import.meta.url));
    assert.equal(createHash('sha256').update(data).digest('hex'),pin);
  }
});

test('fixed front-end emits the same panels as frozen delivery on an acknowledged journal',() => {
  const events = [], nodes = [], rows = [];
  const entry = {agent:{session:{get seq(){return events.length;},surface:{nodes},eventAt:i => events[i]}}};
  const d = createDelivery();
  for (let n = 1;n <= 16;n++) {
    const raw = make(n);
    rows.push(baselineView(raw));
    const message = evidenceMessage(entry,JSON.stringify({evidence:rows.slice(-6)}),
      payload => ({id:'original-'+n,...payload}));
    assert.equal(d.observe([raw]),message.content.map(part => part.text).join('\n'));
    nodes.push(events.length);
    events.push({type:'user/message',data:message});
    nodes.push(events.length);
    events.push({type:'assistant/message',surfaceOp:'append',data:{interrupted:false}});
  }
});

test('an interrupted delivery can be retried without skipping or double-sending evidence',() => {
  const d = createDelivery();
  const attempt = d.prepare([make(1)]);
  assert.throws(() => d.prepare([]),/pending/);
  attempt.discard();
  assert.throws(() => d.recall('E1'),/Unknown/);
  const retry = d.prepare([make(1)]);
  assert.equal(attempt.text,retry.text);
  attempt.commit(); // stale handle has no effect
  retry.commit();
  assert.equal(d.observe([make(1)]),'');
  d.resetContext();
  const anchor = d.observe([]);
  assert.match(anchor,/Current KZ panel/);
  assert.doesNotMatch(anchor,/New evidence from/);
  assert.equal(JSON.parse(d.recall('E1').text).stdout,make(1).stdout);
});

test('the policy changes only first-delivery stream views and cannot overwrite the archive',() => {
  const raw = {...make(1),stdout:'\x1b[31m'+('中'.repeat(2600))+'决定性行\n\x1b[0m',nextAction:'future'};
  const projected = createDelivery({project(view,receipt) {
    assert.equal(receipt.nextAction,undefined);
    assert.ok(Object.isFrozen(receipt));
    assert.ok(view.stdout.length<=1800);
    return {stdout:'检查历史 E1'};
  }});
  const message = projected.observe([raw]);
  const fixedMessage = createDelivery().observe([raw]);
  const marker = 'New evidence from terminal observations';
  assert.equal(message.split(marker)[0],fixedMessage.split(marker)[0]);
  assert.match(message,/检查历史 E1/);
  let reconstructed = '', offset = 0;
  do {
    const page = projected.recall('E1',offset,61);
    reconstructed += page.text;
    offset = page.next_offset;
  } while (offset !== null);
  assert.equal(JSON.parse(reconstructed).stdout,raw.stdout);
  assert.equal(JSON.parse(reconstructed).nextAction,undefined);
});

test('a batch larger than the panel window delivers all receipts once',() => {
  const d = createDelivery();
  const batch = Array.from({length:15},(_,i) => make(i+1));
  const text = d.observe(batch);
  for (const row of batch) {
    const fragment = JSON.stringify(row.stdout);
    assert.equal(text.split(fragment).length,2);
    assert.equal(JSON.parse(d.recall(row.id).text).id,row.id);
  }
});

test('reject conflicts, foreign IDs, out-of-order new rows and invalid projection atomically',() => {
  const d = createDelivery();
  assert.throws(() => d.observe([make(2),make(1)]),/increase/);
  assert.throws(() => d.recall('E2'),/Unknown/);
  d.observe([make(1)]);
  assert.throws(() => d.observe([make(2),{...make(1),stdout:'changed'}]),/Conflicting/);
  assert.throws(() => d.recall('E2'),/Unknown/);
  const otherTask = createDelivery({project:() => ({exitCode:0})});
  assert.throws(() => otherTask.observe([make(1)]),/only stdout and stderr/);
  assert.throws(() => otherTask.recall('E1'),/Unknown/);
  assert.throws(() => d.recall('E1',0,0),/page length/);
});
