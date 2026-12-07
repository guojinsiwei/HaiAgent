// Run inside the frozen solver image. Only timing, identifiers and usage leave the probe.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {randomUUID} from 'node:crypto';
import {pathToFileURL} from 'node:url';

const dir = '/probe-result';
const runtime = name => pathToFileURL('/runtime/kz/' + name);
const privateInput = JSON.parse(fs.readFileSync(0, 'utf8'));
Object.assign(process.env, privateInput.budget, {
  RELAYCORE_API_KEY: privateInput.key,
  DSH_EXPECT_ENDPOINT: 'https://api.relaycore.cn/v1/messages',
  PAIRED_AUDIT_DIR: dir,
  DSH_ROUTE_AUDIT: dir + '/route.jsonl',
});
const {usageFromSSE, costUsage} = await import(runtime('spending-client.mjs'));
await import(runtime('provider-guard.mjs'));
const guarded = globalThis.fetch;
const exchanges = [];
globalThis.fetch = async (url, init) => {
  const body = JSON.parse(init.body);
  assert.equal(body.temperature, 0);
  assert.equal(body.thinking.type, 'disabled');
  assert.equal(body.max_tokens, 16384);
  assert.equal(body.model, 'deepseek-flash');
  assert.equal(body.stream, true);
  const bytes = Buffer.byteLength(init.body);
  assert.ok(bytes > 65536);
  const start = Date.now();
  const response = await guarded(url, init);
  assert.equal(response.status, 200);
  const raw = usageFromSSE(await response.clone().text());
  assert.ok(raw && raw.output_tokens > 0);
  exchanges.push({start, end: Date.now(), bytes, raw, cost: costUsage(raw)});
  return response;
};
await import(runtime('route-audit.mjs'));
const {DeepSeekAdapter, resolveAdapterOptions} = await import(runtime('node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js'));
const model = 'deepseek-flash';
const config = resolveAdapterOptions({
  baseURL: 'https://api.relaycore.cn', thinking: 'disabled', reasoningEffort: 'off', maxTokens: 16384,
  models: [{id: model, contextWindow: 128000, maxTokens: 16384, inputModalities: ['text']}],
});
const adapter = new DeepSeekAdapter({options: () => config,
  resolveAuth: async () => ({headers: {'x-api-key': privateInput.key}}),
  resolveUserId: () => 'hld-relay-transport-acceptance',
  prepareExtensions: async () => ({fields: {}, accept: async () => {}})});
const tool = {name: 'read_receipt', description: 'Return the label for this table.',
  parameters: {type:'object', properties: {}, additionalProperties:false}};
const table = Array.from({length: 2200}, (_, i) =>
  `row ${i} | orchard ${i % 17} | temperature ${i % 29} | wind ${i % 5}\n`).join('');
const text = value => [{type: 'text', text: value}];
const messages = [{role: 'user', content: text(table + '\nCall read_receipt once to obtain the label. Wait for its result.')}];
const usages = [];
async function turn() {
  const blocks = [];
  let usage, finish;
  for await (const event of adapter.stream({provider:'deepseek-official', model, temperature:0,
    maxTokens:16384, messages, tools:[tool], signal:AbortSignal.timeout(360000)})) {
    if (event.type === 'block-end') blocks.push(event.block);
    if (event.type === 'usage') usage = event.usage;
    if (event.type === 'finish') finish = event;
  }
  assert.ok(usage && finish);
  const raw = exchanges.at(-1).raw;
  assert.deepEqual([usage.inputTokens,usage.outputTokens,usage.cacheReadTokens ?? 0,usage.cacheWriteTokens ?? 0],
    [raw.input_tokens,raw.output_tokens,raw.cache_read_input_tokens ?? 0,raw.cache_creation_input_tokens ?? 0]);
  usages.push(usage);
  messages.push({role:'assistant', source:{kind:'model',model,replayState:finish.replayState}, content:blocks});
  return {reason:finish.reason.kind, blocks};
}
const first = await turn();
const calls = first.blocks.filter(b => b.type === 'tool-call');
const label = 'orchard-' + randomUUID();
const followup = label + '. Begin your response with this label. Write the first 65 input rows as a complete Markdown table with all four fields. Do not abbreviate the table.';
if (first.reason === 'tool-calls') {
  assert.equal(calls.length, 1);
  assert.equal(calls[0].name, tool.name);
  messages.push({role:'tool', toolCallId:calls[0].id, content:text(followup)});
} else {
  assert.equal(first.reason,'stop');
  assert.equal(calls.length,0);
  messages.push({role:'user',content:text('Here is the receipt I retrieved for you: '+followup)});
}
const second = await turn();
assert.equal(second.reason, 'stop');
assert.ok(second.blocks.some(b => b.type === 'text' && b.text.includes(label)));
messages.push({role:'user',content:text('Continue with the next 65 rows in the same full table format. Do not omit rows. Include the same label.')});
const third = await turn();
assert.equal(third.reason, 'stop');
assert.ok(third.blocks.some(b => b.type === 'text' && b.text.includes(label)));
assert.ok(usages.slice(1).every(u => u.outputTokens >= 600));
assert.equal(exchanges.length, 3);
fs.writeFileSync(dir + '/verified.json', JSON.stringify({exchanges, usages, matchedToolResult:calls.length===1}), {flag:'wx'});
process.exit(0);
