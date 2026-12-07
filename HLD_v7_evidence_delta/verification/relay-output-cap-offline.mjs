import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {guardedFetch} from './provider-guard.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const thought = {type: 'thinking', thinking: 'unfinished', signature: 'fixture'};
const tool = {type: 'tool_use', id: 'next', name: 'inspect', input: {path: '.'}};
const text = {type: 'text', text: 'visible partial result'};
const receipt = {type: 'tool_result', tool_use_id: 'finished', content: 'prior action complete'};

function sse(block, reason) {
  const frames = [
    {type: 'message_start', message: {id: 'offline', role: 'assistant', usage: {input_tokens: 90, output_tokens: 0}}},
    {type: 'content_block_start', index: 0, content_block: block},
    {type: 'content_block_stop', index: 0},
    {type: 'message_delta', delta: {stop_reason: reason}, usage: {output_tokens: 40}},
    {type: 'message_stop'},
  ];
  return new Response(frames.map(event => 'data: '+JSON.stringify(event)+'\n\n').join(''),
    {headers: {'content-type': 'text/event-stream'}});
}

async function exercise(t, replies, hasTools = true) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'relay-output-cap-'));
  t.after(() => fs.rmSync(directory, {recursive: true}));
  const original = {model: 'deepseek-flash', stream: true, max_tokens: 16384, thinking: {type: 'disabled'},
    tools: hasTools ? [{name: 'inspect', input_schema: {type: 'object'}}] : [],
    messages: [{role: 'user', content: 'Inspect the directory'}, {role: 'assistant',
      content: [{...tool, id: 'finished'}]}, {role: 'user', content: [receipt]}]};
  const requests = [], billed = [];
  const fetch = guardedFetch(async (_url, {body}) => {
    requests.push(JSON.parse(body));
    return sse(...replies[requests.length - 1]);
  }, {directory, budget: {reserve: async () => String(requests.length+1),
    settle: async (lease, usage) => billed.push([lease, usage])}});
  const response = await fetch(endpoint, {body: JSON.stringify(original)});
  return {original, requests, billed, response: await response.text()};
}

test('settles both capped and recovered responses and preserves the tool receipt', async t => {
  const {original, requests, billed, response} = await exercise(t, [[thought, 'max_tokens'], [tool, 'tool_use']]);
  assert.equal(requests.length, 2);
  assert.deepEqual(requests[0], original);
  const {messages, ...continuation} = requests[1];
  const {messages: old, ...unchanged} = original;
  assert.deepEqual(continuation, unchanged);
  assert.deepEqual(messages.slice(0, -1), old.slice(0, -1));
  assert.deepEqual(messages.at(-1).content[0], receipt);
  assert.equal(messages.at(-1).content[1].type, 'text');
  assert.deepEqual(billed.map(([lease, usage]) => [lease,usage.output_tokens]), [['1',40],['2',40]]);
  assert.match(response, /"tool_use"/);
  assert.doesNotMatch(response, /unfinished/);
});

test('recovery is limited to one continuation', async t => {
  const out = await exercise(t, [[thought, 'max_tokens'], [thought, 'max_tokens']]);
  assert.equal(out.requests.length, 2);
  assert.match(out.response, /max_tokens/);
});

test('keeps visible output and calls without tools on the original path', async t => {
  const visible = await exercise(t, [[text, 'max_tokens']]);
  const noTools = await exercise(t, [[thought, 'max_tokens']], false);
  assert.equal(visible.requests.length, 1);
  assert.equal(noTools.requests.length, 1);
});
