import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {endpoint, guardedResponses, model} from './relay-gpt-responses.mjs';

function response(reportedModel = model, id = 'resp_test',
                  usage = {input_tokens: 10, output_tokens: 5, total_tokens: 15}) {
  const final = {id, model: reportedModel, status: 'completed', output: [], usage};
  return new Response(`data: ${JSON.stringify({type: 'response.completed', response: final})}\n\n`,
    {headers: {'content-type': 'text/event-stream'}});
}

function fixture(t, replies) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), 'gpt-response-identity-'));
  t.after(() => fs.rmSync(directory, {recursive: true}));
  const requests = [], reservations = [], settlements = [];
  const key = 'offline-fixture';
  const fetch = guardedResponses(async (_url, init) => {
    requests.push(JSON.parse(init.body));
    return replies.shift();
  }, {directory, key, budget: {
    async reserve() {
      const id = `lease-${reservations.length + 1}`;
      reservations.push(id);
      return id;
    },
    async settle(id, usage) {
      settlements.push([id, usage]);
      if (usage === null) throw Error('usage_unavailable');
    },
  }});
  const invoke = () => fetch(endpoint, {headers: {authorization: `Bearer ${key}`},
    body: JSON.stringify({model, max_output_tokens: 128, stream: true, input: 'input'})});
  return {directory, requests, reservations, settlements, invoke};
}

test('withholds the mismatched response and reissues the unchanged input under a new lease', async t => {
  const f = fixture(t, [response('unexpected-model'), response()]);
  assert.match(await (await f.invoke()).text(), /resp_test/);
  assert.deepEqual(f.requests[0], f.requests[1]);
  assert.deepEqual(f.reservations, ['lease-1', 'lease-2']);
  assert.deepEqual(f.settlements.map(([id, usage]) => [id, usage?.output_tokens ?? null]),
    [['lease-1', null], ['lease-2', 5]]);
  const receipts = fs.readFileSync(path.join(f.directory, 'gpt-settlement.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(receipts[0].identity.reported_model, 'unexpected-model');
  assert.equal(receipts[1].status, 'completed');
  assert.equal(fs.existsSync(path.join(f.directory, 'provider-stop.json')), false);
});

test('retains both unknown charges if the next response also lacks a valid identity', async t => {
  const f = fixture(t, [response('other'), response(model, null)]);
  await assert.rejects(f.invoke(), /unexpected_gpt_model_identity/);
  assert.deepEqual(f.settlements, [['lease-1', null], ['lease-2', null]]);
  await assert.rejects(f.invoke(), /gpt_request_admission_closed/);
  assert.equal(f.requests.length, 2);
  assert.equal(fs.existsSync(path.join(f.directory, 'provider-stop.json')), true);
});

test('does not repeat an unrelated HTTP failure', async t => {
  const f = fixture(t, [new Response('', {status: 401})]);
  await assert.rejects(f.invoke(), /gpt_http_401/);
  assert.equal(f.requests.length, 1);
  assert.deepEqual(f.settlements, [['lease-1', null]]);
});

test('a normal completion uses only one physical lease', async t => {
  const f = fixture(t, [response()]);
  assert.match(await (await f.invoke()).text(), /resp_test/);
  assert.deepEqual(f.reservations, ['lease-1']);
});

test('refreshes a malformed usage receipt once before exposing any output', async t => {
  const invalid = response(model, 'resp_inconsistent', {input_tokens: 10, output_tokens: 5, total_tokens: 14});
  const f = fixture(t, [invalid, response()]);
  const returned = await (await f.invoke()).text();
  assert.match(returned, /resp_test/);
  assert.doesNotMatch(returned, /resp_inconsistent/);
  assert.deepEqual(f.requests[0], f.requests[1]);
  assert.deepEqual(f.settlements.map(([id, usage]) => [id, usage?.output_tokens ?? null]),
    [['lease-1', null], ['lease-2', 5]]);
  const events = fs.readFileSync(path.join(f.directory, 'route.jsonl'), 'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(events.filter(event => event.event === 'usage_retry').length, 1);
});

test('does not guess usage or retry again when both receipts are invalid', async t => {
  const invalid = {input_tokens: 10, output_tokens: 5, total_tokens: 14};
  const f = fixture(t, [response(model, 'resp_first', invalid), response(model, 'resp_second', invalid)]);
  await assert.rejects(f.invoke(), /invalid_gpt_usage/);
  await assert.rejects(f.invoke(), /gpt_request_admission_closed/);
  assert.deepEqual(f.settlements, [['lease-1', null], ['lease-2', null]]);
  assert.equal(f.requests.length, 2);
});
