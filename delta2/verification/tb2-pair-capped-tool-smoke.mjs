import assert from 'node:assert/strict';
import {mkdtempSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {guardedFetch} from './provider-guard.mjs';
import {decodeSSE, validateMessages} from './messages-protocol.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const previousTool = {type: 'tool_use', id: 'completed', name: 'record', input: {item: 'previous'}};
const receipt = {type: 'tool_result', tool_use_id: previousTool.id, content: 'entry recorded'};
const request = {
  model: 'deepseek-flash', stream: true, max_tokens: 16384, temperature: 0,
  thinking: {type: 'disabled'},
  tools: [{name: 'record', input_schema: {type: 'object', properties: {item: {type: 'string'}}}}],
  messages: [
    {role: 'user', content: 'Record each entry once.'},
    {role: 'assistant', content: [previousTool]},
    {role: 'user', content: [receipt]}
  ]
};

// Surf3 circuit-fibsqrt delta2 emitted these capped block types in order:
// [thinking], [thinking], [thinking, tool_use]. Only their shapes are replayed.
const thinking = {type: 'thinking', thinking: ''};
const tool = id => ({type: 'tool_use', id, name: 'record', input: {item: 'next'}});
function stream(blocks, reason, partial = null) {
  const rows = [{type: 'message_start', message: {id: 'fixture', role: 'assistant',
    model: request.model, usage: {input_tokens: 23, output_tokens: 0}}}];
  for (const [index, block] of blocks.entries()) {
    rows.push({type: 'content_block_start', index, content_block: block});
    if (partial !== null && block.type === 'tool_use') {
      rows.push({type: 'content_block_delta', index, delta: {type: 'input_json_delta', partial_json: partial}});
    }
    rows.push({type: 'content_block_stop', index});
  }
  rows.push({type: 'message_delta', delta: {stop_reason: reason}, usage: {output_tokens: 11}},
    {type: 'message_stop'});
  return rows.map(event => 'data: '+JSON.stringify(event)+'\n\n').join('');
}
const success = stream([tool('confirmed')], 'tool_use');

function fixture(t, wires, original = request) {
  const directory = mkdtempSync(join(tmpdir(), 'delta2-capped-tool-'));
  t.after(() => rmSync(directory, {recursive: true, force: true}));
  const sent = [], leases = [], settlements = [];
  const effects = ['previous'];
  let clock = 0;
  const fetch = guardedFetch(async (_url, init) => {
    const index = sent.length;
    sent.push(JSON.parse(init.body));
    assert.ok(index < wires.length, 'unexpected upstream request');
    return new Response(wires[index], {headers: {'content-type': 'text/event-stream'}});
  }, {directory, maxAttempts: 4, clock: () => clock, sleep: async ms => {clock += ms;}, budget: {
    reserve: async () => {const lease = String(leases.length + 1); leases.push(lease); return lease;},
    settle: async (lease, usage) => settlements.push({lease, usage})
  }});

  // Stand-in for the downstream tool consumer, with a non-idempotent effect and no deduplication.
  async function run() {
    const response = await fetch(endpoint, {body: JSON.stringify(original)});
    const raw = await response.text();
    assert.equal(validateMessages(raw).complete, true);
    for (const event of decodeSSE(raw).events) {
      if (event.type === 'content_block_start' && event.content_block.type === 'tool_use') {
        effects.push(event.content_block.input.item);
      }
    }
    return raw;
  }
  function verifyLedgerAndHistory() {
    assert.equal(sent.length, wires.length);
    assert.equal(leases.length, wires.length);
    assert.deepEqual(settlements, leases.map(lease => ({lease, usage: {input_tokens: 23, output_tokens: 11}})));
    for (const body of sent) {
      const {messages, ...settings} = body;
      const {messages: history, ...originalSettings} = original;
      assert.deepEqual(settings, originalSettings);
      assert.deepEqual(messages.slice(0, history.length - 1), history.slice(0, -1));
      const receipts = messages.flatMap(message => Array.isArray(message.content)
        ? message.content.filter(block => block.type === 'tool_result') : []);
      assert.deepEqual(receipts, [receipt]);
      const calls = messages.flatMap(message => Array.isArray(message.content)
        ? message.content.filter(block => block.type === 'tool_use') : []);
      assert.deepEqual(calls, [previousTool]);
    }
  }
  return {effects, run, verifyLedgerAndHistory};
}

test('recovers the final circuit-fibsqrt response shape without dispatching its capped tool', async t => {
  // The terminal HTTP attempt was attempt 0 and its last user message had no tool receipt.
  const previousTurn = {...request, messages: [...request.messages,
    {role: 'assistant', content: 'The earlier entry is recorded.'},
    {role: 'user', content: 'Continue with the next entry.'}]};
  const terminated = stream([thinking, tool('discarded')], 'max_tokens');
  const f = fixture(t, [terminated, success], previousTurn);
  assert.equal(await f.run(), success);
  assert.deepEqual(f.effects, ['previous', 'next']);
  f.verifyLedgerAndHistory();
});

test('stress: handles three consecutive caps using the recorded shapes in one logical request', async t => {
  const onlyThinking = stream([thinking], 'max_tokens');
  const withTool = stream([thinking, tool('discarded')], 'max_tokens');
  const f = fixture(t, [onlyThinking, onlyThinking, withTool, success]);
  assert.equal(await f.run(), success);
  assert.deepEqual(f.effects, ['previous', 'next']);
  f.verifyLedgerAndHistory();
});

test('does not dispatch a syntactically truncated tool argument', async t => {
  const fragment = {...tool('incomplete'), input: {}};
  const bad = stream([thinking, fragment], 'max_tokens', '{"item":');
  assert.equal(validateMessages(bad).reason, 'invalid_tool_json');
  const f = fixture(t, [bad, success]);
  assert.equal(await f.run(), success);
  assert.deepEqual(f.effects, ['previous', 'next']);
  f.verifyLedgerAndHistory();
});

test('reports cap exhaustion after four settled attempts without dispatching draft tools', async t => {
  const draft = stream([thinking, tool('discarded')], 'max_tokens');
  const f = fixture(t, Array(4).fill(draft));
  await assert.rejects(f.run(), error => /relay_output_cap_exhausted/i.test(String(error.code)+' '+error.message));
  assert.deepEqual(f.effects, ['previous']);
  f.verifyLedgerAndHistory();
});

test('passes a successful tool response byte for byte on the first attempt', async t => {
  const f = fixture(t, [success]);
  assert.equal(await f.run(), success);
  assert.deepEqual(f.effects, ['previous', 'next']);
  f.verifyLedgerAndHistory();
});
