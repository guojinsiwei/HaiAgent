import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm, readdir } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { LlmAdapter } from '@deepseek-ai/dsh-llm';
import { UsageLedger, RunLimit, StateProjectionCompaction, createDsh, runTask, resumeTask } from '../src/dsh.mjs';

class OfflineAdapter extends LlmAdapter {
  constructor() { super(); this.calls = []; this.solver = 0; }
  async *stream(options) {
    this.calls.push(structuredClone({ system: options.system, messages: options.messages, maxTokens: options.maxTokens }));
    const system = String(options.system ?? '');
    let block;
    if (system.includes('THLD planner')) block = { type: 'text', text: JSON.stringify({ route: { obligation: 'G0', claim: 'fixture may fail', test: 'run probe', expected: 'public result' }, goalOperations: [] }) };
    else if (system.includes('THLD critic')) {
      const prompt = JSON.stringify(options.messages);
      const evidence = prompt.match(/ev-[a-f0-9]{16}/)?.[0];
      block = { type: 'text', text: JSON.stringify({ accept: true, evidence: [evidence], checks: [{ obligation: 'G0', satisfied: true, evidence: [evidence], reason: 'public fixture passed' }] }) };
    } else if (system.includes('THLD monitor')) block = { type: 'text', text: JSON.stringify({ routeOutcome: 'supported', progress: true, replan: false, reason: 'public fixture passed', goalOperations: [] }) };
    else if (this.solver++ === 0) block = { type: 'tool-call', id: 'fixture-call', name: 'probe', arguments: '{}' };
    else block = { type: 'text', text: 'Fixture completed.' };
    yield { type: 'block-start', index: 0, blockType: block.type };
    yield { type: 'block-end', index: 0, block };
    yield { type: 'usage', usage: { inputTokens: 10, outputTokens: 5, cacheReadTokens: 0, cacheWriteTokens: 0 } };
    yield { type: 'finish', reason: { kind: block.type === 'tool-call' ? 'tool-calls' : 'stop' } };
  }
}

class FailureAdapter extends LlmAdapter {
  async *stream() {
    yield { type: 'finish', reason: { kind: 'error', failure: { code: 'UPSTREAM_FIXTURE', message: 'fixture provider rejected request' } } };
  }
}

test('thinking-off model advertises the validated off reasoning route', async () => {
  const ctx = await createDsh({ model: { provider: 'fixture-route', model: 'fixture-model', api: 'anthropic-messages', baseURL: 'https://fixture.invalid', thinking: false, reasoningEfforts: { off: 'off', high: 'high' } }, withTools: false });
  try {
    const config = await ctx.llm.resolveCallConfig({ provider: 'fixture-route', model: 'fixture-model', reasoningEffort: 'off', maxTokens: 32 });
    assert.equal(config.reasoningEffort, 'off');
  } finally { await ctx.fiber.dispose(); }
});

test('provider failure code and message survive the unknown-usage guard', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'thld-v2-failure-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const result = await runTask({ task: 'fixture', directory, model: { provider: 'fixture', model: 'fixture-model' }, adapter: new FailureAdapter(), withTools: false });
  assert.equal(result.status, 'engineering_failure');
  assert.equal(result.errorCode, 'UPSTREAM_FIXTURE');
  assert.equal(result.error, 'fixture provider rejected request');
  assert.equal(result.usage.unknown, 1);
  const events = await readFile(join(directory, 'events.jsonl'), 'utf8');
  assert.match(events, /UPSTREAM_FIXTURE/);
});

test('shared request ceiling rejects request 401 before creating a reservation', () => {
  const ledger = new UsageLedger({ maxRequests: 400 });
  for (let i = 0; i < 400; i++) {
    const row = ledger.reserve(i % 3 ? 'solver' : 'planner', { maxTokens: 10 });
    ledger.settle(row, { inputTokens: 1, outputTokens: 1 }, 'stop');
  }
  assert.throws(() => ledger.reserve('critic', { maxTokens: 10 }), error => error instanceof RunLimit && error.reason === 'request_budget_exhausted');
  assert.equal(ledger.snapshot().requests, 400);
  assert.equal(ledger.snapshot().unknown, 0);
});

test('unknown provider usage blocks subsequent dispatch without replay', () => {
  const ledger = new UsageLedger();
  const row = ledger.reserve('solver', { maxTokens: 10 });
  ledger.settle(row, null, 'error');
  assert.throws(() => ledger.reserve('solver', { maxTokens: 10 }), /unknown provider usage/);
  assert.equal(ledger.snapshot().requests, 1);
});

test('run manifests reject inline credentials', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'thld-v2-secret-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  await assert.rejects(runTask({ task: 'fixture', directory, model: { provider: 'x', model: 'y', apiKey: 'must-not-persist' }, adapter: new OfflineAdapter(), withTools: false }), /environment variable/);
  assert.equal((await readdir(directory)).includes('run.json'), false);
});

test('state projection compaction summary has no provider usage', async () => {
  const result = await StateProjectionCompaction.prototype.summarize.call({}, {}, { id: 'missing' });
  assert.equal(result.provider, 'local');
  assert.equal(result.model, 'thld-state-projection');
  assert.equal('usage' in result, false);
});

test('real DSH loop filters raw output and reaches evidence-backed submission offline', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'thld-v2-dsh-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const adapter = new OfflineAdapter();
  const result = await runTask({ task: 'Run the public fixture and finish only when it passes.', directory,
    model: { provider: 'fixture', model: 'fixture-model', temperature: 0 }, adapter, withTools: false,
    setup: ctx => ctx.tools.register({ name: 'probe', description: 'Run fixture', parameters: { type: 'object', properties: {} },
      output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
      async execute() { return `${'RAW_NOISE\n'.repeat(2000)}1 passed in 0.1s`; } }) });
  assert.equal(result.status, 'submitted', JSON.stringify(result));
  assert.equal(result.officialSuccess, null);
  assert.equal(result.usage.unknown, 0);
  assert.deepEqual(adapter.calls.map(call => String(call.system).includes('THLD planner') ? 'planner' : String(call.system).includes('THLD critic') ? 'critic' : 'solver'), ['planner', 'solver', 'solver', 'critic']);
  const solverHistory = JSON.stringify(adapter.calls[2].messages);
  assert.match(solverHistory, /1 passed/);
  assert.doesNotMatch(solverHistory, /RAW_NOISERAW_NOISE/);
  const events = await readFile(join(directory, 'events.jsonl'), 'utf8');
  assert.match(events, /route_opened/);
  assert.match(events, /completion_review/);
});

test('resume restores semantic cache and aggregate budgets without replaying a command', async t => {
  const directory = await mkdtemp(join(tmpdir(), 'thld-v2-resume-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const adapter = new OfflineAdapter();
  let executions = 0;
  const setup = ctx => ctx.tools.register({ name: 'probe', description: 'Run fixture', parameters: { type: 'object', properties: {} },
    output: { schema: { type: 'string' }, render: (_args, value) => [{ type: 'text', text: value }] },
    async execute() { executions++; return '1 failed'; } });
  const first = await runTask({ task: 'Fix the fixture.', directory, limits: { maxRequests: 2 },
    model: { provider: 'fixture', model: 'fixture-model' }, adapter, withTools: false, setup });
  assert.equal(first.status, 'stopped');
  assert.equal(first.stopReason, 'request_budget_exhausted');
  assert.equal(first.usage.requests, 2);
  assert.equal(executions, 1);
  assert.ok((await readdir(join(directory, 'evidence'))).some(name => name.endsWith('.txt')));
  const callsBefore = adapter.calls.length;
  const resumed = await resumeTask({ directory, adapter, withTools: false, setup });
  assert.equal(resumed.status, 'stopped');
  assert.equal(resumed.usage.requests, 2);
  assert.equal(adapter.calls.length, callsBefore);
  assert.equal(executions, 1);
  const intent = JSON.parse(await readFile(join(directory, 'resume-001-intent.json'), 'utf8'));
  assert.equal(intent.priorRequests, 2);
  assert.match(intent.rule, /no command/);
});
