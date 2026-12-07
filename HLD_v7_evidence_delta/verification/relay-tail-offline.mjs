import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {guardedFetch} from './provider-guard.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const text = {type: 'text', text: 'partial'};
const tool = {type: 'tool_use', id: 'next', name: 'inspect', input: {path: '.'}};
const receipt = {type: 'tool_result', tool_use_id: 'earlier', content: 'committed'};

function stream(block, stop_reason) {
  const frames = [
    {type: 'message_start', message: {id: 'fixture', role: 'assistant', usage: {input_tokens: 90, output_tokens: 0}}},
    {type: 'content_block_start', index: 0, content_block: block},
    {type: 'content_block_stop', index: 0},
    {type: 'message_delta', delta: {stop_reason}, usage: {output_tokens: 38}},
    {type: 'message_stop'},
  ];
  return new Response(frames.map(e => 'data: '+JSON.stringify(e)+'\n\n').join(''),
    {headers: {'content-type': 'text/event-stream'}});
}

async function run(t, replies, native = true) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'relay-tail-'));
  t.after(() => fs.rmSync(directory, {recursive: true}));
  const original = {model: 'deepseek-flash', max_tokens: 16384, stream: true, temperature: 0,
    thinking: {type: 'disabled'}, messages: native ? [
      {role: 'user', content: 'Inspect the directory'},
      {role: 'assistant', content: [{...tool, id: 'earlier'}]},
      {role: 'user', content: [receipt]},
    ] : [{role: 'user', content: 'Return JSON with the requested fields'}]};
  if (native) original.tools = [{name: 'inspect', input_schema: {type: 'object'}}];
  const requests = [], billed = [];
  const fetch = guardedFetch(async (_url, {body}) => {
    requests.push(JSON.parse(body));
    return stream(...replies[requests.length - 1]);
  }, {directory, budget: {reserve: async () => String(requests.length+1),
    settle: async (lease, usage) => billed.push([lease, usage.output_tokens])}});
  const response = await fetch(endpoint, {body: JSON.stringify(original)});
  return {requests, billed, original, response: await response.text()};
}

test('retries partial visible output and keeps committed receipts', async t => {
  const out = await run(t, [[text, 'max_tokens'], [tool, 'tool_use']]);
  assert.equal(out.requests.length, 2);
  assert.deepEqual(out.requests[0], out.original);
  assert.deepEqual({...out.requests[1],messages:out.original.messages}, out.original);
  assert.deepEqual(out.requests[1].messages.at(-1).content[0], receipt);
  assert.deepEqual(out.billed, [['1',38],['2',38]]);
  assert.match(out.response, /tool_use/);
});

test('retries capped auxiliary JSON with no tool request', async t => {
  const json = {type:'text',text:'{"result":"complete"}'};
  const out = await run(t, [[text, 'max_tokens'], [json, 'end_turn']], false);
  assert.equal(out.requests.length, 2);
  assert.equal(out.requests[1].messages[0].content[0].text, out.original.messages[0].content);
  assert.equal(out.requests[1].max_tokens, 16384);
  assert.equal(out.billed.length, 2);
  assert.match(out.response, /complete/);
});

test('does not repeat a complete tool action and recovers only once', async t => {
  const toolOut = await run(t, [[tool, 'max_tokens']]);
  const capOut = await run(t, [[text, 'max_tokens'], [text, 'max_tokens']], false);
  assert.equal(toolOut.requests.length, 1);
  assert.equal(capOut.requests.length, 2);
  assert.match(capOut.response, /max_tokens/);
});
