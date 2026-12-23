import test from 'node:test';
import assert from 'node:assert/strict';
import {archived9} from './tail9.mjs';

const usage = {input_tokens: 120, output_tokens: 17, total_tokens: 137,
  input_tokens_details: {cached_tokens: 100}, output_tokens_details: {reasoning_tokens: 7}};
const tool = {type: 'tool-call', name: 'read', id: 'call_a|fc_b', arguments: '{ "filePath": "a.py" }'};
const row = {number: 4, model: 'gpt-6.2-sol', role: 'solver', usage, blocks: [tool]};
async function decode(value) {
  const res = archived9(value);
  assert.equal(res.status, 200);
  assert.equal(res.headers.get('content-type'), 'text/event-stream');
  return (await res.text()).trim().split('\n\n').map(frame => {
    const [name, data] = frame.split('\n');
    const event = JSON.parse(data.slice(6));
    assert.equal(name, 'event: ' + event.type);
    return event;
  });
}

test('round-trips mixed messages, ids, arguments and settled usage without counting cache twice', async () => {
  const blocks = [{type: 'reasoning', text: 'same\nline'}, {type: 'text', text: '复核'}, tool,
    ...['grep','glob','kz_history','kz_update'].map((name,i) => ({...tool,name,id:'call_'+i+'|fc_'+i}))];
  const events = await decode({...row,blocks});
  assert.deepEqual(events[0].response.output, []);
  assert.equal(events.at(-1).type, 'response.completed');
  const {output, usage: actual, model} = events.at(-1).response;
  assert.equal(model, row.model);
  assert.deepEqual(actual, usage);
  assert.equal(output.length, blocks.length);
  for (const [i, b] of blocks.entries()) {
    const [add, delta, done] = events.slice(1+3*i,4+3*i);
    assert.equal(add.type, 'response.output_item.added');
    assert.equal(delta.output_index, i);
    assert.equal(delta.delta, b.text ?? b.arguments);
    assert.equal(done.type, 'response.output_item.done');
    assert.deepEqual(done.item, output[i]);
    if (b.type === 'tool-call') {
      assert.equal(output[i].call_id+'|'+output[i].id, b.id);
      assert.equal(output[i].name, b.name);
      assert.equal(add.item.arguments, '');
      assert.equal(output[i].arguments, b.arguments);
    }
  }
});
test('monitor text is replayed verbatim and missing total is derived from raw counts', async () => {
  const text = '{"continue":true}\n';
  const events = await decode({...row, role: 'monitor', usage:{input_tokens:2,output_tokens:3},
    blocks:[{type:'text',text}]});
  assert.equal(events.at(-1).response.output[0].content[0].text, text);
  assert.equal(events.at(-1).response.usage.total_tokens, 5);
});
test('rejects unsupported roles, models, malformed blocks, duplicate calls and inconsistent totals', () => {
  for (const bad of [{role:'monitor'},{role:'critic'},{model:'gpt-6.1-sol'},{number:-1},
    {blocks:[]},{blocks:[tool,tool]},{blocks:[tool,{...tool,id:'call_c|fc_b'}]},
    {usage:{...usage,total_tokens:237}},{usage:{...usage,input_tokens_details:{cached_tokens:121}}},
    {usage:{inputTokens:1,outputTokens:1}}, {usage:null}]) {
    assert.throws(() => archived9({...row,...bad}), /prefix_tail_/);
  }
  for (const patch of [{name:'bash'},{name:'write'},{name:'kz_shell'},{type:'image'},
    {id:'foo'},{id:'a|b|c'},{id:'|b'},{arguments:'['},{arguments:'[]'},{arguments:null}]) {
    assert.throws(() => archived9({...row,blocks:[tool,{...tool,id:'c|d',...patch}]}), /prefix_tail_/);
  }
});
