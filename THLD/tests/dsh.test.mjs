import { defaultPolicy } from '../src/policy.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createServer } from 'node:http';
import { LlmAdapter } from '@deepseek-ai/dsh-llm';
import { runTask, UsageLedger } from '../src/dsh.mjs';
import { runOfflineDemo } from '../examples/offline.mjs';

class FixtureAdapter extends LlmAdapter {
  constructor(respond) { super(); this.respond = respond; this.requests = []; }
  async *stream(options) {
    this.requests.push(options);
    const response = await this.respond(options, this.requests.length);
    if (response.fail) throw new Error(response.fail);
    const block = response.tool ? { type: 'tool-call', id: `call-${this.requests.length}`, name: response.tool, arguments: JSON.stringify(response.args ?? {}) } : { type: 'text', text: response.text ?? 'done' };
    if (response.preamble) {
      yield { type: 'block-start', index: 0, blockType: 'text' };
      yield { type: 'block-end', index: 0, block: { type: 'text', text: response.preamble } };
    }
    const index = response.preamble ? 1 : 0;
    yield { type: 'block-start', index, blockType: block.type };
    yield { type: 'block-end', index, block };
    if (!response.noUsage) yield { type: 'usage', usage: { inputTokens: 20, outputTokens: 10, cacheReadTokens: 4 } };
    yield { type: 'finish', reason: { kind: response.tool ? 'tool-calls' : 'stop' } };
  }
}
const model = { provider: 'fixture', model: 'fixture-model' };
const temporary = () => mkdtemp(join(tmpdir(), 'thld-dsh-'));
const plainController = () => ({ status: { state: 'completed' }, panel: () => 'current-panel', beforeStep: async () => 'current-panel', beforeFinish: async () => null, observe: async () => 'FILTERED', readEvidence: async () => 'raw' });

test('native AgentLoop filters persisted tools before next request and reuses one current panel', async () => {
  const directory = await temporary();
  let state = 'initial-panel';
  const adapter = new FixtureAdapter((_options, n) => n < 3 ? { tool: 'probe' } : { text: 'finished' });
  const result = await runTask({ task: 'inspect fixture', directory, model, adapter, tools: false,
    controllerFactory: () => ({ ...plainController(), panel: () => state, beforeStep: async () => state,
      observe: async () => { state = 'changed-panel'; return 'FILTERED'; } }),
    setup: ctx => ctx.tools.register({ name: 'probe', description: 'A fixture tool', parameters: { type: 'object', properties: {} },
      output: { schema: { type: 'string' }, render: (_, value) => [{ type: 'text', text: value }] }, execute: async () => 'VERBATIM_NOISY_OUTPUT'.repeat(1000) }) });
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.equal(result.answer, 'finished');
  assert.equal(adapter.requests.length, 3);
  const last = JSON.stringify(adapter.requests.at(-1).messages.map(m => m.content));
  assert.ok(last.includes('FILTERED'));
  assert.ok(!last.includes('VERBATIM_NOISY_OUTPUT'));
  assert.equal(last.match(/changed-panel/g)?.length, 1);
  assert.ok(last.includes('initial-panel'), 'historical prefix retained');
  assert.deepEqual(adapter.requests[1].messages.slice(0,adapter.requests[0].messages.length),adapter.requests[0].messages);
  assert.equal(result.usage.accountedTokens, 102);
  await assert.rejects(runTask({ task: 'duplicate', directory, model, adapter, tools: false }), /EEXIST/);
});

test('auxiliary and solver calls share usage and native evidence restoration', async () => {
  const directory = await temporary();
  const adapter = new FixtureAdapter((options, n) => options.system === 'aux' ? { text: 'planned' } : n === 2 ? { tool: 'thld_evidence', args: { id: 'fixture', start: 1, offset: 3 } } : { text: 'done' });
  let fetched;
  let planned = false;
  const result = await runTask({ task: 'inspect', directory, model, adapter, tools: false,
    controllerFactory: ({ complete }) => ({ ...plainController(),
      beforeStep: async () => { if (!planned) { await complete({ role: 'planner', system: 'aux', prompt: 'plan' }); planned = true; } return 'plan'; },
      readEvidence: async (id, options) => { fetched = { id, options }; return 'original evidence'; } }) });
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.deepEqual(result.usage.records.map(r => r.role), ['planner', 'solver', 'solver']);
  assert.equal(fetched.options.offset, 3);
  assert.ok(JSON.stringify(adapter.requests.at(-1).messages).includes('original evidence'));
});

test('provider unknown usage is retained and never replayed', async () => {
  const directory = await temporary();
  const adapter = new FixtureAdapter(() => ({ fail: 'transport lost' }));
  const result = await runTask({ task: 'inspect', directory, model, adapter, tools: false, controllerFactory: plainController });
  assert.equal(result.status, 'engineering_failure');
  assert.equal(adapter.requests.length, 1);
  assert.equal(result.usage.unknown, 1);
  assert.ok(result.usage.accountedTokens > 0);
  assert.equal(JSON.parse(await readFile(join(directory, 'result.json'), 'utf8')).status, 'engineering_failure');
});

test('shared budget refuses before the adapter and counts cache input once', () => {
  const ledger = new UsageLedger({ maxRequests: 1, maxTokens: 10000 });
  const row = ledger.reserve({ messages: [], maxTokens: 10 }, 'solver');
  ledger.settle(row, { inputTokens: 100, outputTokens: 5, cacheReadTokens: 20, cacheWriteTokens: 3 }, 'stop');
  assert.equal(ledger.total, 128);
  assert.throws(() => ledger.reserve({ messages: [] }, 'critic'), /budget exhausted/);
  const unknown = new UsageLedger();
  const pending = unknown.reserve({ messages: [], maxTokens: 10 }, 'solver');
  unknown.settle(pending, { inputTokens: 0, outputTokens: 0, totalTokens: 0 }, 'error');
  assert.equal(pending.status, 'unknown');
  assert.ok(unknown.total > 0);
});

test('native shell executes only in the supplied workspace with captured result', async () => {
  const directory = await temporary();
  const win = process.platform === 'win32';
  const adapter = new FixtureAdapter((_options, n) => n === 1 ? { tool: win ? 'pwsh' : 'bash', args: { description: 'Print the native integration test marker', command: win ? "Write-Output 'THLD_NATIVE_OK'" : "printf THLD_NATIVE_OK" } } : { text: 'done' });
  let output;
  const result = await runTask({ task: 'print fixture marker', directory, cwd: directory, model, adapter,
    controllerFactory: () => ({ ...plainController(), observe: async observation => { output = observation; return observation.text; } }) });
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.ok(output.text.includes('THLD_NATIVE_OK'), output.text);
  assert.equal(output.exitCode, 0);
});

test('complete native Controller/filter/Planner/Solver/Critic chain', async () => {
  const result = await runOfflineDemo(await temporary());
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.equal(result.controller.state, 'completed');
  assert.equal(result.controller.protocolErrors, 0);
  assert.deepEqual(result.usage.records.map(r => r.role), ['solver', 'solver', 'planner', 'solver', 'critic']);
});

test('native loop adopts an evidenced semantic switch without adding model calls', async () => {
  const directory = await temporary();
  const first = 'Split CSV fields at every comma.';
  const second = 'Track quoting state before recognizing a CSV delimiter.';
  let solverCalls = 0;
  let plannerCalls = 0;
  let probes = 0;
  const adapter = new FixtureAdapter(options => {
    if (options.system) {
      const input = JSON.parse(options.messages[0].content[0].text);
      const evidence = input.context.match(/"id":"([a-f0-9]{64})"/)?.[1];
      if (input.contract.includes('"route"')) {
        plannerCalls++;
        return { text: JSON.stringify({ route: plannerCalls === 1 ? first : second, checks: ['Quoted commas preserve field boundaries.'],
          ...(plannerCalls === 1 ? {} : { change: { dimension: 'mechanism', before: 'Split every comma', after: 'Recognize quoting state', reason: 'The actual probe reports that quoted commas create extra fields.', evidence: [evidence] } }) }) };
      }
      if (input.contract.includes('"replan"')) return { text: JSON.stringify({ replan: true, reason: 'Quoted commas invalidate unconditional splitting.' }) };
      return { text: JSON.stringify({ complete: true, evidence: [evidence], reason: 'The quoted-comma probe now passes.' }) };
    }
    solverCalls++;
    if (solverCalls <= 3) return { tool: 'csv_probe', args: { mode: 'split' } };
    const state = JSON.stringify(options.messages);
    assert.ok(state.includes(second), 'replacement route must reach the actual Solver request');
    assert.ok(state.lastIndexOf(second)>state.lastIndexOf(first), 'newest guidance supersedes historical route');
    return solverCalls === 4 ? { tool: 'csv_probe', args: { mode: 'quoted' } } : { text: 'Verified quoted CSV delimiters.' };
  });
  const result = await runTask({ task: 'Parse CSV fields including quoted commas.', policy:{...defaultPolicy(),version:1}, directory, model, adapter, tools: false,
    limits: { maxTokens: 300000, maxOutputTokens: 16384, auxiliaryMaxOutputTokens: 16384 },
    setup: ctx => ctx.tools.register({ name: 'csv_probe', description: 'Check quoted-comma field boundaries',
      parameters: { type: 'object', properties: { mode: { type: 'string' } }, required: ['mode'] },
      output: { schema: { type: 'object' }, render: (_, value) => [{ type: 'text', text: value.stdout }] },
      execute: async args => { probes++; return { exitCode: args.mode === 'quoted' ? 0 : 1, stdout: args.mode === 'quoted' ? 'PASS: quoted comma retains two fields' : 'FAIL: quoted comma creates three fields' }; } }) });
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.equal(probes, 4);
  assert.equal(plannerCalls, 2);
  assert.deepEqual(result.usage.records.map(r => r.role), ['planner', 'solver', 'solver', 'solver', 'monitor', 'planner', 'solver', 'solver', 'critic']);
  assert.equal(adapter.requests.length, 9);
  for (const request of adapter.requests.filter(r => r.system)) assert.equal(request.maxTokens, 16384);
  const events = (await readFile(join(directory, 'events.jsonl'), 'utf8')).trim().split('\n').map(JSON.parse);
  const switched = events.filter(e => e.type === 'route_switched');
  assert.equal(switched.length, 1);
  assert.equal(switched[0].from.route, first);
  assert.equal(switched[0].to.route, second);
});

test('request deadline cancels the native agent and retains unknown reservation', async () => {
  const adapter = new FixtureAdapter(async options => {
    await new Promise(resolve => options.signal.aborted ? resolve() : options.signal.addEventListener('abort', resolve, { once: true }));
    return { fail: 'aborted fixture' };
  });
  const result = await runTask({ task: 'deadline fixture', directory: await temporary(), model, adapter, tools: false,
    controllerFactory: plainController, limits: { requestTimeoutMs: 40, timeoutMs: 1000 } });
  assert.equal(result.status, 'engineering_failure');
  assert.equal(adapter.requests.length, 1);
  assert.equal(result.usage.unknown, 1);
});

test('upstream pi-ai adapter reaches a loopback OpenAI-compatible endpoint', async () => {
  let calls = 0;
  const server = createServer(async (req, res) => {
    calls++;
    for await (const _chunk of req) { /* consume body without persisting it */ }
    res.writeHead(200, { 'Content-Type': 'text/event-stream' });
    const chunk = (choices, usage) => `data: ${JSON.stringify({ id: 'fixture-http', object: 'chat.completion.chunk', created: 1, model: 'fixture-http', choices, ...(usage ? { usage } : {}) })}\n\n`;
    res.write(chunk([{ index: 0, delta: { role: 'assistant', content: 'loopback reply' }, finish_reason: null }]));
    res.write(chunk([{ index: 0, delta: {}, finish_reason: 'stop' }]));
    res.write(chunk([], { prompt_tokens: 11, completion_tokens: 5, total_tokens: 16 }));
    res.end('data: [DONE]\n\n');
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const previous = process.env.THLD_FIXTURE_KEY;
  process.env.THLD_FIXTURE_KEY = 'local-fixture-no-secret';
  try {
    const result = await runTask({ task: 'local transport check', directory: await temporary(), tools: false,
      model: { provider: 'thld-fixture-http', model: 'fixture-http', baseURL: `http://127.0.0.1:${server.address().port}/v1`, apiKeyEnv: 'THLD_FIXTURE_KEY' },
      controllerFactory: plainController });
    assert.equal(result.status, 'completed', JSON.stringify(result));
    assert.equal(result.answer, 'loopback reply');
    assert.equal(result.usage.accountedTokens, 16);
    assert.equal(calls, 1);
  } finally {
    if (previous === undefined) delete process.env.THLD_FIXTURE_KEY; else process.env.THLD_FIXTURE_KEY = previous;
    await new Promise(resolve => server.close(resolve));
  }
});

test('native compaction reduces old assistant history and charges its shared ledger', async () => {
  let solverCalls = 0;
  const adapter = new FixtureAdapter(options => options.purpose === 'compaction' ? { text: 'Earlier tool probe succeeded; complete the task.' }
    : ++solverCalls <= 12 ? { tool: 'probe', preamble: `discussion step ${solverCalls} `.repeat(750) } : { text: 'done' });
  adapter.resolveModel = async (provider, id) => ({ provider, id, name: id, context: { contextWindow: 24000 } });
  const result = await runTask({ task: 'check compaction', directory: await temporary(), model, adapter, tools: false, controllerFactory: plainController, limits: { maxTokens: 1000000 },
    setup: ctx => ctx.tools.register({ name: 'probe', description: 'Probe', parameters: { type: 'object', properties: {} },
      output: { schema: { type: 'string' }, render: (_, value) => [{ type: 'text', text: value }] }, execute: async () => 'probe passed' }) });
  assert.equal(result.status, 'completed', JSON.stringify(result));
  assert.ok(result.usage.records.some(r => r.role === 'compaction'), JSON.stringify(result.usage));
  const last = JSON.stringify(adapter.requests.at(-1).messages);
  assert.ok(last.length < 60000, String(last.length));
  assert.ok(!last.includes('discussion step 1 '));
});

test('historical currency budget shares roles, retains unknown and has no cumulative token cap', () => {
  const ledger = new UsageLedger({ maxTokens: null, maxRequests: 400, maxOutputTokens: 16384, inputCeilingTokens: 128000, maxCostMicroCny: 8000000 });
  const row = ledger.reserve({ messages: [], maxTokens: 16384 }, 'planner');
  assert.equal(row.reservedMicroCny, 387072);
  ledger.settle(row, { inputTokens: 100, outputTokens: 5, cacheReadTokens: 21, cacheWriteTokens: 3 }, 'stop');
  assert.equal(row.costMicroCny, 247);
  const pending = ledger.reserve({ messages: [], maxTokens: 16384 }, 'solver');
  ledger.settle(pending, { inputTokens: 100, outputTokens: 1 }, 'error');
  assert.equal(ledger.summary().accountedMicroCny, 387319);
  assert.throws(() => ledger.reserve({ messages: [] }, 'critic'), /Unknown provider usage/);
  const tight = new UsageLedger({ maxTokens: null, maxOutputTokens: 16384, inputCeilingTokens: 128000, maxCostMicroCny: 387071 });
  assert.throws(() => tight.reserve({ messages: [], maxTokens: 16384 }, 'solver'), /cost budget exhausted/);
  assert.equal(tight.records.length, 0);
});

test('shared native tool ceiling prevents excess execution and subsequent model calls', async () => {
  let executions = 0;
  const adapter = new FixtureAdapter(() => ({ tool: 'probe' }));
  const result = await runTask({ task: 'tool limit', directory: await temporary(), model, adapter, tools: false,
    controllerFactory: plainController, limits: { maxTools: 1 },
    setup: ctx => ctx.tools.register({ name: 'probe', description: 'Probe', parameters: { type: 'object', properties: {} },
      output: { schema: { type: 'string' }, render: (_, value) => [{ type: 'text', text: value }] }, execute: async () => { executions++; return 'ok'; } }) });
  assert.equal(executions, 1);
  assert.equal(adapter.requests.length, 2);
  assert.equal(result.usage.tools, 1);
  assert.match(result.error, /tool budget exhausted/);
});

test('matched Anthropic wire explicitly disables thinking and sets temperature zero for all roles', async () => {
  const requests = [];
  const server = createServer(async (req, res) => {
    let raw = ''; for await (const chunk of req) raw += chunk;
    requests.push({ url: req.url, body: JSON.parse(raw) });
    res.writeHead(200, { 'Content-Type': 'text/event-stream' });
    const emit = value => res.write(`event: ${value.type}\ndata: ${JSON.stringify(value)}\n\n`);
    emit({ type: 'message_start', message: { id: 'fixture', type: 'message', role: 'assistant', model: 'deepseek-flash', content: [], stop_reason: null, usage: { input_tokens: 100, output_tokens: 0, cache_read_input_tokens: 21, cache_creation_input_tokens: 3 } } });
    emit({ type: 'content_block_start', index: 0, content_block: { type: 'text', text: '' } });
    emit({ type: 'content_block_delta', index: 0, delta: { type: 'text_delta', text: 'done' } });
    emit({ type: 'content_block_stop', index: 0 });
    emit({ type: 'message_delta', delta: { stop_reason: 'end_turn', stop_sequence: null }, usage: { output_tokens: 5 } });
    emit({ type: 'message_stop' }); res.end();
  });
  await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
  const previous = process.env.THLD_FIXTURE_KEY;
  process.env.THLD_FIXTURE_KEY = 'local-fixture-no-secret';
  try {
    let planned = false;
    const result = await runTask({ task: 'matched wire', directory: await temporary(), tools: false,
      model: { provider: 'matched-fixture', model: 'deepseek-flash', api: 'anthropic-messages', baseURL: `http://127.0.0.1:${server.address().port}/token`, apiKeyEnv: 'THLD_FIXTURE_KEY', contextWindow: 128000, maxTokens: 16384, temperature: 0, thinking: false, reasoningEfforts: { off: 'off', high: 'high' } },
      limits: { maxTokens: null, maxRequests: 400, maxTools: 600, maxOutputTokens: 16384, auxiliaryMaxOutputTokens: 16384, inputCeilingTokens: 128000, maxCostMicroCny: 8000000 },
      controllerFactory: ({ complete }) => ({ ...plainController(), beforeStep: async () => { if (!planned) { planned = true; await complete({ role: 'planner', system: 'plan', prompt: 'plan' }); } return 'planned'; } }) });
    assert.equal(result.status, 'completed', JSON.stringify(result));
    assert.equal(requests.length, 2);
    for (const { url, body } of requests) {
      assert.equal(new URL(url, 'http://localhost').pathname, '/token/v1/messages');
      assert.equal(body.model, 'deepseek-flash');
      assert.equal(body.temperature, 0);
      assert.deepEqual(body.thinking, { type: 'disabled' });
      assert.equal(body.max_tokens, 16384);
    }
    assert.equal(result.usage.accountedMicroCny, 494);
  } finally {
    if (previous === undefined) delete process.env.THLD_FIXTURE_KEY; else process.env.THLD_FIXTURE_KEY = previous;
    await new Promise(resolve => server.close(resolve));
  }
});
