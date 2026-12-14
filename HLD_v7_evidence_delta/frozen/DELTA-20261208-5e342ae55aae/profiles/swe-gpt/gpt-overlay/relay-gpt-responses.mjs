import fs from 'node:fs';
import { SpendingClient } from './spending-client.mjs';

export const endpoint = 'https://api.relaycore.cn/v1/responses';
export const model = 'gpt-6.1-sol';

export function usageForLedger(usage) {
  const input = usage?.input_tokens;
  const output = usage?.output_tokens;
  const cached = usage?.input_tokens_details?.cached_tokens ?? 0;
  const written = usage?.input_tokens_details?.cache_write_tokens ?? 0;
  if (![input, output, cached, written].every(n => Number.isSafeInteger(n) && n >= 0) ||
      cached + written > input || usage.total_tokens !== input + output) throw Error('invalid_gpt_usage');
  return {input_tokens: input - cached - written, output_tokens: output,
    cache_read_input_tokens: cached, cache_creation_input_tokens: written};
}

export async function completedStream(response) {
  if (!response.headers.get('content-type')?.includes('text/event-stream')) throw Error('expected_responses_sse');
  const reader = response.body.getReader();
  const decoder = new TextDecoder('utf-8', {fatal: true});
  let buffer = '', size = 0;
  const frames = [], doneItems = new Map();
  try {
    while (true) {
      const {done, value} = await reader.read();
      size += value?.byteLength ?? 0;
      if (size > 16 * 1024 * 1024) throw Error('gpt_response_size_limit');
      buffer += done ? decoder.decode() + '\n\n' : decoder.decode(value, {stream: true});
      let boundary;
      while ((boundary = /\r?\n\r?\n/.exec(buffer))) {
        const frame = buffer.slice(0, boundary.index);
        buffer = buffer.slice(boundary.index + boundary[0].length);
        const data = frame.split(/\r?\n/).filter(line => line.startsWith('data:')).map(line => line.slice(5).trimStart()).join('\n');
        frames.push(frame);
        if (!data || data === '[DONE]') continue;
        const event = JSON.parse(data);
        if (event.type === 'response.output_item.done' && event.item?.type === 'function_call') {
          if (doneItems.has(event.item.id)) throw Error('duplicate_gpt_tool_item');
          doneItems.set(event.item.id, event.item);
        }
        if (event.type === 'error') throw Error('gpt_responses_error_event');
        if (!['response.completed', 'response.incomplete', 'response.failed'].includes(event.type)) continue;
        const final = event.response;
        if (final?.model !== model || typeof final.id !== 'string' || !final.id) {
          const reported = final?.model;
          throw Object.assign(Error('unexpected_gpt_model_identity'), {identity: {
            event: event.type,
            reported_model: typeof reported === 'string' && /^[\w.:-]{1,128}$/.test(reported) ? reported : null,
            has_response_id: typeof final?.id === 'string' && Boolean(final.id),
          }});
        }
        const usage = usageForLedger(final.usage);
        let reject = final.status !== 'completed' ? 'incomplete_gpt_response' : null;
        const calls = final.output?.filter(item => item.type === 'function_call') ?? [];
        const callIds = new Set();
        for (const item of calls) {
          const delivered = doneItems.get(item.id);
          let args;
          try { args = JSON.parse(item.arguments); } catch {}
          if (!args || typeof args !== 'object' || Array.isArray(args) || !item.call_id || !item.name ||
              callIds.has(item.call_id) || delivered?.arguments !== item.arguments || delivered?.name !== item.name ||
              delivered?.call_id !== item.call_id) reject = 'invalid_gpt_tool_arguments';
          callIds.add(item.call_id);
        }
        if (calls.length !== doneItems.size) reject = 'unmatched_gpt_tool_receipt';
        return {body: frames.join('\n\n') + '\n\n', usage, final, reject};
      }
      if (done) throw Error('gpt_stream_missing_final_receipt');
    }
  } finally {
    void reader.cancel().catch(() => {});
  }
}

export function guardedResponses(nativeFetch, {directory, key, budget = new SpendingClient()}) {
  let blocked = false;
  const record = (name, event) => fs.appendFileSync(`${directory}/${name}.jsonl`,
    JSON.stringify({time: Date.now(), ...event}) + '\n');
  return async (input, init) => {
    if (blocked) throw Error('gpt_request_admission_closed');
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const headers = new Headers(init?.headers);
    if (url !== endpoint || !key || headers.get('authorization') !== `Bearer ${key}`) throw Error('gpt_route_credentials_mismatch');
    const request = JSON.parse(init.body);
    if (request.model !== model || request.stream !== true || !Number.isSafeInteger(request.max_output_tokens)) {
      throw Error('invalid_gpt_request_shape');
    }
    request.store = false;
    request.reasoning = {...request.reasoning, effort: 'low'};
    delete request.temperature;
    headers.delete('content-length');
    const stop = (name, reason) => {
      blocked = true;
      fs.writeFileSync(`${directory}/${name}.json`, JSON.stringify({reason, kind: 'protocol'}));
    };
    for (let attempt = 0; ; attempt += 1) {
      let lease;
      try {
        lease = await budget.reserve(endpoint, {...init, body: JSON.stringify({model, max_tokens: request.max_output_tokens})});
      } catch (error) {
        stop('budget-stop', error.message);
        throw error;
      }
      record('route', {event: 'request', model, lease});
      const timeout = AbortSignal.timeout(360000);
      const signal = init.signal ? AbortSignal.any([init.signal, timeout]) : timeout;
      let result, upstream;
      try {
        upstream = await nativeFetch(input, {...init, headers, signal, body: JSON.stringify(request), redirect: 'error'});
        record('route', {event: 'response', status: upstream.status, lease});
        if (!upstream.ok) {
          await upstream.body?.cancel();
          throw Error(`gpt_http_${upstream.status}`);
        }
        result = await completedStream(upstream);
      } catch (error) {
        record('gpt-settlement', {lease, status: 'unknown', reason: error.message, identity: error.identity});
        // Nothing in the buffered stream has reached the caller. A single new
        // lease can recover this protocol failure while preserving the old one.
        try { await budget.settle(lease, null); }
        catch (settlementError) {
          if (settlementError.message !== 'usage_unavailable') {
            stop('budget-stop', settlementError.message);
            throw settlementError;
          }
        }
        const retryEvent = error.identity ? 'identity_retry' :
          error.message === 'invalid_gpt_usage' ? 'usage_retry' : null;
        if (retryEvent && attempt === 0 && !blocked && !init.signal?.aborted) {
          record('route', {event: retryEvent, lease});
          continue;
        }
        stop('provider-stop', 'gpt_request_or_usage_failed');
        throw error;
      }
      record('gpt-settlement', {lease, response_id: result.final.id, model: result.final.model, usage: result.usage,
        provider_usage: result.final.usage, status: result.final.status, rejected: result.reject});
      try { await budget.settle(lease, result.usage); }
      catch (error) { stop('budget-stop', error.message); throw error; }
      if (result.reject) {
        stop('provider-stop', result.reject);
        throw Error(result.reject);
      }
      const responseHeaders = new Headers(upstream.headers);
      responseHeaders.delete('content-length');
      responseHeaders.delete('content-encoding');
      return new Response(result.body, {headers: responseHeaders, status: upstream.status});
    }
  };
}

if (process.env.PAIRED_AUDIT_DIR && process.env.RELAYCORE_API_KEY) {
  globalThis.fetch = guardedResponses(globalThis.fetch, {directory: process.env.PAIRED_AUDIT_DIR, key: process.env.RELAYCORE_API_KEY});
}

