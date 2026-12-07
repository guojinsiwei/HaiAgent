import { runTask } from './thld/src/dsh.mjs';

let raw = '';
for await (const chunk of process.stdin) raw += chunk;
const input = JSON.parse(raw);
if (!input.key || !input.task) throw new Error('task and model key are required');
process.env.THLD_MODEL_KEY = input.key;
process.env.PATH = `/opt/kz-python/bin:${process.env.PATH ?? ''}`;
input.key = undefined;

const result = await runTask({
  task: input.task,
  directory: '/logs/agent/thld-v2',
  cwd: process.cwd(),
  model: {
    provider: 'taotoken', model: 'deepseek-flash', api: 'anthropic-messages',
    baseURL: 'https://api.taotoken.net/token', apiKeyEnv: 'THLD_MODEL_KEY',
    contextWindow: 128000, maxTokens: 16384, temperature: 0, thinking: false,
    reasoningEfforts: { off: 'off', high: 'high' }
  },
  limits: {
    maxRequests: 400, maxTools: 600, auxiliaryMaxOutputTokens: 16384,
    maxOutputTokens: 16384, requestTimeoutMs: 180000, timeoutMs: 7200000
  }
});
console.log(JSON.stringify({ status: result.status, stopReason: result.stopReason, errorCode: result.errorCode, usage: result.usage }));
