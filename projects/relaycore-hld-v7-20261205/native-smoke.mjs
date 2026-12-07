import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

const runtime = process.argv[2];
const auditDir = process.argv[3];
const offline = process.argv[4] === 'offline';
const origin = 'https://api.relaycore.cn';
const model = 'deepseek-flash';
const key = offline ? 'offline-never-transmitted' : fs.readFileSync(0, 'utf8').trim();
assert.ok(key);
process.env.RELAYCORE_API_KEY = key;
process.env.DSH_EXPECT_ENDPOINT = origin + '/v1/messages';
process.env.DSH_ROUTE_AUDIT = path.join(auditDir, 'route.jsonl');
const marker = 'result-' + randomUUID();
const tool = {name:'lookup_probe', description:'Return the synthetic marker when called with code relay-17.',
  parameters:{type:'object', properties:{code:{type:'string'}}, required:['code']}};
const user = {role:'user', content:[{type:'text', text:'Call lookup_probe exactly once with code relay-17. When it returns, reply with only its result verbatim.'}]};
const counts = [];
let requests = 0;
const nativeFetch = globalThis.fetch;

function makeFixture(n) {
  const text = n === 1 ? {type:'tool_use',id:'fixture-id',name:tool.name,input:{code:'relay-17'}} : {type:'text',text:marker};
  const events = [
    {type:'message_start',message:{type:'message',role:'assistant',model,usage:{input_tokens:10,output_tokens:0}}},
    {type:'content_block_start',index:0,content_block:text},
    {type:'content_block_stop',index:0},
    {type:'message_delta',delta:{stop_reason:n === 1 ? 'tool_use' : 'end_turn'},usage:{output_tokens:4}},
    {type:'message_stop'}
  ];
  return new Response(events.map(e=>'event: '+e.type+'\ndata: '+JSON.stringify(e)+'\n\n').join(''),
    {headers:{'content-type':'text/event-stream'}});
}

const returnedModels = [];
globalThis.fetch = async function(input, init) {
  assert.equal(input, origin + '/v1/messages');
  assert.ok(++requests <= 2);
  const headers = new Headers(init.headers);
  assert.equal(headers.get('authorization'), 'Bearer ' + key);
  assert.equal(headers.has('x-api-key'), false);
  const body = JSON.parse(init.body);
  assert.equal(body.model,model);
  assert.equal(body.stream,true);
  assert.equal(body.temperature,0);
  assert.equal(body.thinking.type,'disabled');
  assert.ok(body.max_tokens <= 256 && body.tools[0].input_schema.properties.code);
  if (requests === 2) assert.equal(body.messages.at(-1).content[0].type,'tool_result');
  const response = offline ? makeFixture(requests) : await nativeFetch(input,init);
  assert.equal(response.status,200,'HTTP '+response.status);
  assert.match(response.headers.get('content-type') ?? '',/text\/event-stream/);
  const wire = await response.clone().text();
  const events = wire.split(/\r?\n/).filter(l=>l.startsWith('data:')).map(l=>JSON.parse(l.slice(5)));
  returnedModels.push(events.find(e=>e.type==='message_start')?.message?.model);
  assert.ok(returnedModels.at(-1));
  return response;
};
await import(pathToFileURL(path.join(runtime, 'kz/route-audit.mjs')));
const {DeepSeekAdapter,resolveAdapterOptions} = await import(pathToFileURL(path.join(runtime,'kz/node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js')));
const config = resolveAdapterOptions({baseURL:origin, thinking:'disabled',reasoningEffort:'off',
  maxTokens:256,models:[{id:model,contextWindow:128000,maxTokens:256,inputModalities:['text']}]});
const adapter = new DeepSeekAdapter({options:()=>config,resolveAuth:async()=>({headers:{'x-api-key':key}}),
  resolveUserId:()=>'hld-v7-route-check', prepareExtensions:async()=>({fields:{},accept:async()=>{}})});
async function call(messages) {
  const blocks = [];
  let reason, usage, replayState;
  for await(const event of adapter.stream({provider:'deepseek-official',model,temperature:0,maxTokens:256,
    messages,tools:[tool],signal:AbortSignal.timeout(90000)})) {
    if (event.type==='block-end') blocks.push(event.block);
    if (event.type==='usage') usage = event.usage;
    if (event.type==='finish') {
      reason = event.reason.kind;
      replayState = event.replayState;
    }
  }
  assert.ok(usage?.inputTokens + (usage?.cacheReadTokens ?? 0) > 0 && usage?.outputTokens > 0);
  counts.push(usage);
  return {blocks,reason,source:{kind:'model',model,replayState}};
}
try {
  const first = await call([user]);
  assert.equal(first.reason,'tool-calls');
  const calls = first.blocks.filter(b=>b.type==='tool-call');
  assert.equal(calls.length,1);
  assert.equal(calls[0].name,tool.name);
  assert.equal(JSON.parse(calls[0].arguments).code,'relay-17');
  const second = await call([user,{role:'assistant',source:first.source,content:first.blocks},
    {role:'tool',toolCallId:calls[0].id,content:[{type:'text',text:marker}]}]);
  assert.equal(second.reason,'stop');
  assert.equal(second.blocks.filter(b=>b.type==='text').map(b=>b.text).join('').trim(),marker);
  const result = {passed:true,offline,endpoint:origin+'/v1/messages',model,returnedModels,requests,usage:counts,
    nativeAdapter:'@deepseek-ai/dsh-llm-deepseek',matchedToolResult:true};
  fs.writeFileSync(path.join(auditDir,'result.json'), JSON.stringify(result, null, 2)+'\n', {flag:'wx'});
  console.log(JSON.stringify(result));
} catch(e) {
  if (offline) console.error(e.cause?.stack ?? e.stack);
  console.error(String(e?.message ?? 'Failed').replaceAll(key,'[redacted]').slice(0,350));
  process.exitCode=1;
}
