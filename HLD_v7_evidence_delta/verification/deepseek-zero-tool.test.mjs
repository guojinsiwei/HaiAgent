import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { guardedFetch } from './provider-guard.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const text = {type: 'text', text: 'result'};
const tool = {type: 'tool_use', id: 'tool-1', name: 'inspect', input: {}};

function stream(block, reason) {
  const events = [
    {type: 'message_start', message: {id: 'fixture', usage: {input_tokens: 30, output_tokens: 0}}},
    {type: 'content_block_start', index: 0, content_block: block},
    {type: 'content_block_stop', index: 0},
    {type: 'message_delta', delta: {stop_reason: reason}, usage: {output_tokens: 6}},
    {type: 'message_stop'},
  ];
  return new Response(events.map(event => `data: ${JSON.stringify(event)}\n\n`).join(''),
    {headers: {'content-type': 'text/event-stream'}});
}

function fixture(t, replies) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'deepseek-zero-tool-'));
  t.after(() => fs.rmSync(directory, {recursive: true}));
  const requests = [], settled = [];
  const fetch = guardedFetch(async (_url, {body}) => {
    requests.push(JSON.parse(body));
    return stream(...replies[requests.length - 1]);
  }, {directory, budget: {reserve: async () => String(requests.length + 1),
    settle: async (lease, usage) => settled.push([lease, usage.output_tokens])}});
  const ask = tools => fetch(endpoint, {body: JSON.stringify({model: 'deepseek-flash', stream: true,
    max_tokens: 16384, tools, messages: [{role: 'user', content: 'Return the result.'}]})});
  return {ask, requests, settled};
}

test('settles a zero-tool protocol error and returns only the corrected response', async t => {
  const {ask, requests, settled} = fixture(t, [[text, 'tool_use'], [text, 'end_turn']]);
  const response = await ask([]);
  assert.equal(requests.length, 2);
  assert.deepEqual(requests[1].tools, []);
  assert.equal(requests[1].max_tokens, 16384);
  assert.match(requests[1].messages[0].content[1].text, /No tools are available/);
  assert.deepEqual(settled, [['1', 6], ['2', 6]]);
  assert.match(await response.text(), /end_turn/);
});

test('stops after one repair if the provider repeats the invalid stop', async t => {
  const {ask, requests, settled} = fixture(t, [[text, 'tool_use'], [text, 'tool_use']]);
  await assert.rejects(ask([]), /unexpected_tool_stop_without_tools/);
  assert.equal(requests.length, 2);
  assert.equal(settled.length, 2);
});

test('leaves ordinary tool requests alone', async t => {
  const {ask, requests} = fixture(t, [[tool, 'tool_use']]);
  assert.match(await (await ask([{name: 'inspect', input_schema: {type: 'object'}}])).text(), /tool_use/);
  assert.equal(requests.length, 1);
});
