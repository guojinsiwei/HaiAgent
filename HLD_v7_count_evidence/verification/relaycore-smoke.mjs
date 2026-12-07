import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {pathToFileURL} from 'node:url';

const origin = 'https://api.relaycore.cn';
const routes = {
  deepseek: {model:'deepseek-flash', file:'relaycore-deepseek-test.key'},
  mimo: {model:'mimo-v2.6-flash', file:'relaycore-mimo-test.key'}
};
const instruction = 'Call lookup_probe using code relaycore-17. After receiving the tool result, reply with only the token it returned.';
const tool = {name:'lookup_probe',description:'Get a synthetic test marker',
  input_schema:{type:'object',properties:{code:{type:'string'}},required:['code']}};
const marker = 'RC-17-OK';

// The model cannot execute anything. This one fixed result tests the tool
// protocol that the HLD Messages adapter needs.
export async function smoke(request, model) {
  const user = {role:'user', content:instruction};
  const common = {model, max_tokens:128, temperature:0, tools:[tool]};
  const a = await request('/v1/messages',{...common,messages:[user],tool_choice:{type:'tool',name:tool.name}});
  assert.equal(a.stop_reason,'tool_use','Expected an actual Messages tool_use stop');
  const calls = a.content?.filter(b=>b.type==='tool_use')??[];
  assert.equal(calls.length,1);
  const [call] = calls;
  assert.equal(call.name,tool.name);
  assert.equal(call.input?.code,'relaycore-17');
  assert.ok(typeof call.id==='string' && call.id.length>0);
  const b = await request('/v1/messages',{...common,messages:[user,{role:'assistant',content:a.content},
    {role:'user',content:[{type:'tool_result',tool_use_id:call.id,content:marker}]}],tool_choice:{type:'auto'}});
  assert.equal(b.stop_reason,'end_turn');
  assert.equal(b.content?.filter(x=>x.type==='text').map(x=>x.text).join('').trim(),marker);
  const usage = [a,b].map(response=>{
    const u=response.usage;
    assert.ok(Number.isSafeInteger(u?.input_tokens)&&Number.isSafeInteger(u?.output_tokens),'Missing Messages usage counters');
    return Object.fromEntries(['input_tokens','output_tokens','cache_creation_input_tokens','cache_read_input_tokens']
      .filter(field=>Number.isSafeInteger(u[field])).map(field=>[field,u[field]]));
  });
  return {requested_model:model,returned_models:[a.model,b.model],passed:true,usage};
}

export async function runRelayCore(routeName, key) {
  const route = routes[routeName];
  assert.ok(route,'Choose deepseek or mimo');
  if(key===undefined)
  try {key=(await readFile(new URL('../../.runtime-secrets/'+route.file,import.meta.url),'utf8')).trim();}
  catch(error) {
    if(error.code!=='ENOENT')throw error;
    throw Error('Missing local test credential: '+route.file);
  }
  assert.match(key,/^sk-[\w-]+$/u,'Invalid test credential format');
  async function request(endpoint, body) {
    const response=await fetch(origin+endpoint,{redirect:'error',signal:AbortSignal.timeout(90000),method:body?'POST':'GET',
      headers:{authorization:'Bearer '+key,'anthropic-version':'2023-06-01','content-type':'application/json'},
      ...(body?{body:JSON.stringify(body)}:{})});
    if(!response.ok)throw Error(endpoint+' returned HTTP '+response.status);
    return response.json();
  }
  const listed=await request('/v1/models');
  assert.ok(listed.data?.some(x=>x.id===route.model),'This key does not advertise '+route.model);
  return smoke(request,route.model);
}

if(process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  try {console.log(JSON.stringify(await runRelayCore(process.argv[2]??'deepseek'),null,2));}
  catch(error) {
    // No remote response body, request headers or model text is logged.
    console.error((error.message??'Failed').replace(/sk-[\w-]+/gu,'[redacted]'));
    process.exitCode=1;
  }
}
