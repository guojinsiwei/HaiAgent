import { runTask } from './thld/src/dsh.mjs';
import { writeFile } from 'node:fs/promises';
let raw = ''; for await (const chunk of process.stdin) raw += chunk;
const input = JSON.parse(raw); process.env.THLD_MODEL_KEY = input.key;
const configuration = {
  model: { provider: 'taotoken', model: 'deepseek-flash', api: 'anthropic-messages',
    baseURL: 'https://api.taotoken.net/token', apiKeyEnv: 'THLD_MODEL_KEY',
    contextWindow: 128000, maxTokens: 16384, temperature: 0, thinking: false,
    reasoningEfforts: { off: 'off', high: 'high' } },
  limits: { maxRequests: 400, maxTools: 600, maxTokens: null, inputCeilingTokens: 128000,
    maxCostMicroCny: 8000000, auxiliaryMaxOutputTokens: 16384, maxOutputTokens: 16384,
    requestTimeoutMs: 180000, timeoutMs: 7200000 }
};
await writeFile('/logs/agent/thld/effective-config.json', JSON.stringify(configuration, null, 2));
const result = await runTask({ task: input.task, directory: '/logs/agent/thld', cwd: process.cwd(), ...configuration });
console.log(JSON.stringify({ status: result.status, tokens: result.usage.accountedTokens, microCny: result.usage.accountedMicroCny }));
