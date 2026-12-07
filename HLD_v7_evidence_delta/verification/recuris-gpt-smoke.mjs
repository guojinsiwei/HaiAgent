import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const root = path.resolve(process.argv[2]);
const {endpoint, model, guardedResponses} = await import(pathToFileURL(path.join(root, 'gpt-overlay/relay-gpt-responses.mjs')));
const directory = path.join(root, 'gpt-smoke');
fs.mkdirSync(directory, {recursive: true, mode: 0o700});
const keyFile = root.includes('surf3') ? path.join(root, '../gemini-gpt-3x5-20261114/private/gpt') :
  path.join(os.homedir(), '.config/hld-benchmark-credentials/relaycore-gpt-recuris.key');
const stat = fs.lstatSync(keyFile);
if (!stat.isFile() || (stat.mode & 0o777) !== 0o600 || stat.uid !== process.getuid()) throw Error('invalid_gpt_smoke_credential_file');
const key = fs.readFileSync(keyFile, 'utf8').trim();
const settled = [];
let requests = 0;
const budget = {
  async reserve(url, init) {
    if (url !== endpoint || JSON.parse(init.body).max_tokens !== 128 || requests >= 2) throw Error('invalid_smoke_reservation');
    return ++requests;
  },
  async settle(id, usage) {
    settled.push({id, usage});
  },
};
const call = guardedResponses(fetch, {directory, key, budget});
const tools = [{type: 'function', name: 'record_check', strict: false, parameters: {type: 'object',
  properties: {value: {type: 'string'}}, required: ['value'], additionalProperties: false}}];

async function ask(input, choice) {
  const body = {model, stream: true, max_output_tokens: 128, input, tools, tool_choice: choice};
  const response = await call(endpoint, {method: 'POST', headers: {authorization: `Bearer ${key}`,
    'content-type': 'application/json'}, body: JSON.stringify(body), signal: AbortSignal.timeout(90000)});
  const data = (await response.text()).split('\n').filter(line => line.startsWith('data: ')).map(line => JSON.parse(line.slice(6)));
  return data.find(event => event.type === 'response.completed').response;
}

const instruction = {role: 'user', content: 'Call record_check with value ready. After its result, reply only with the exact returned text.'};
const first = await ask([instruction], {type: 'function', name: 'record_check'});
const tool = first.output.find(item => item.type === 'function_call');
if (!tool || tool.name !== 'record_check' || JSON.parse(tool.arguments).value !== 'ready') throw Error('gpt_smoke_invalid_tool');
const second = await ask([instruction, {type: 'function_call', call_id: tool.call_id, name: tool.name, arguments: tool.arguments},
  {type: 'function_call_output', call_id: tool.call_id, output: 'RECURIS-SMOKE-OK'}], 'none');
const text = second.output.flatMap(item => item.content ?? []).filter(part => part.type === 'output_text').map(part => part.text).join('');
if (text.trim() !== 'RECURIS-SMOKE-OK' || requests !== 2 || settled.some(row => !row.usage)) throw Error('gpt_smoke_failed');
const record = {passed: true, endpoint, model, response_ids: [first.id, second.id], requests, settled};
fs.writeFileSync(path.join(root, 'GPT-SMOKE.json'), JSON.stringify(record, null, 2) + '\n', {flag: 'wx', mode: 0o600});
console.log(JSON.stringify(record));
