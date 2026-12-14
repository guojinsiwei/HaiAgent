import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {guardedFetch} from './provider-guard.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
process.env.DSH_EXPECT_ENDPOINT = endpoint;
const token = 'offline-credential';
const body = JSON.stringify({model:'deepseek-flash', messages:[{role:'user', content:'probe'}]});

async function rejectAndRead(status, contentType, responseBody) {
  const directory = mkdtempSync(join(tmpdir(), 'tb2-provider-error-'));
  let calls = 0;
  const fetch = guardedFetch(async () => {
    calls++;
    return new Response(responseBody, {status, headers:{
      'content-type':contentType, 'x-request-id':'offline-request-id'
    }});
  }, {directory, maxAttempts:1, budget:{
    reserve:async () => 'offline-lease', settle:async () => {}, halt:async () => {}
  }});
  try {
    await assert.rejects(fetch(endpoint, {body, headers:{'x-api-key':token}}));
    assert.equal(calls, 1);
    const events = readFileSync(join(directory,'provider-events.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
    const headers = events.find(row => row.event === 'response_headers');
    const response = events.find(row => row.event === 'response');
    assert.equal(headers.ids['x-request-id'], 'offline-request-id');
    assert.equal(response.lease, headers.lease);
    assert.equal(response.status, status);
    return response;
  } finally {
    rmSync(directory, {recursive:true, force:true});
  }
}

const rejection = await rejectAndRead(400, 'application/json', JSON.stringify({error:{
  type:'invalid_request_error', message:`messages[1]: unexpected tool_use_id\nKey: ${token}`
}}));
assert.equal(rejection.code, 'invalid_request_error');
assert.equal(rejection.error_message, 'messages[1]: unexpected tool_use_id Key: [redacted]');

const streamError = {type:'error', error:{type:'invalid_request_error', message:'x'.repeat(2048)}};
const stream = await rejectAndRead(200, 'text/event-stream', `data: ${JSON.stringify(streamError)}\n\n`);
assert.equal(stream.error_message.length, 1024);
assert.equal(stream.error_message_truncated, true);

const noMessage = await rejectAndRead(400, 'text/html', '<html>Bad Request</html>');
assert.equal(Object.hasOwn(noMessage, 'error_message'), false);
console.log('3 zero-model provider error logging checks passed');
