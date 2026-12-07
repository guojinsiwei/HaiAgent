import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,copyFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {pathToFileURL} from 'node:url';

async function setup(t, replies) {
  const dir=await mkdtemp(path.join(tmpdir(),'hld-transport-test-'));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  for(const file of ['spending-client.mjs','messages-protocol.mjs'])await copyFile(
    new URL('../../HLD_v7_review/verification/scheme-protocol/'+file,import.meta.url),path.join(dir,file));
  await copyFile(new URL('./transport/provider-guard.mjs',import.meta.url),path.join(dir,'provider-guard.mjs'));
  const {guardedFetch}=await import(pathToFileURL(path.join(dir,'provider-guard.mjs')));
  const url='https://api.taotoken.net/token/v1/messages', requests=[],settlements=[];
  const input={method:'POST',body:JSON.stringify({model:'fixture',stream:true,
    tools:[{name:'write',input_schema:{type:'object'}}],messages:[{role:'user',content:'Save a label.'}]})};
  const fetch=guardedFetch(async()=>{
    const payload=replies[requests.length-1];
    const events=[{type:'message_start',message:{usage:{input_tokens:3}}},
      {type:'content_block_start',index:0,content_block:{type:'tool_use',name:'write',id:'t1',input:{}}},
      ...[payload.slice(0,3),payload.slice(3)].map(partial_json=>({type:'content_block_delta',index:0,delta:{type:'input_json_delta',partial_json}})),
      {type:'content_block_stop',index:0},{type:'message_delta',delta:{stop_reason:'tool_use'},usage:{output_tokens:2}},
      {type:'message_stop'}];
    return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),{headers:{'content-type':'text/event-stream'}});
  },{directory:dir,sleep:async()=>{},clock:()=>0,budget:{
    reserve:async(url,init)=>{requests.push(JSON.parse(init.body));return String(requests.length);},
    settle:async(lease,usage)=>settlements.push({lease,usage}),halt:async()=>{}}});
  return {call:()=>fetch(url,input),requests,settlements,dir};
}

test('two malformed replies receive distinct, parser-grounded corrections; only the final valid message is returned',async t=>{
  const malformed='{"label":"private'+'\\'+'s"}';
  const run=await setup(t,[malformed,malformed,'{"label":"ok"}']);
  const text=await (await run.call()).text();
  assert.ok(!text.includes('private'));
  assert.match(text,/ok/);
  const notices=run.requests.slice(1).map(r=>r.messages.at(-1).content);
  assert.equal(notices.length,2);
  assert.match(notices[0],/\(write\) had invalid_escape/);
  assert.match(notices[1],/one small independently valid tool call/);
  assert.notEqual(notices[0],notices[1]);
  assert.ok(notices.every(n=>!n.includes('private')));
  assert.equal(run.settlements.length,3);
  assert.ok(run.settlements.every(x=>x.usage.input_tokens===3 && x.usage.output_tokens===2));
  const log=await readFile(path.join(run.dir,'provider-events.jsonl'),'utf8');
  assert.ok(!log.includes('private'));
  assert.match(log,/"issue":"invalid_escape"/);
});

test('three validly framed but non-object arguments exhaust the original allowance without tool delivery',async t=>{
  const run=await setup(t,['[]','42','null']);
  await assert.rejects(run.call(),/Provider unavailable/);
  assert.equal(run.settlements.length,3);
  assert.equal(run.requests.length,3);
  assert.match(run.requests[1].messages.at(-1).content,/expected_object/);
  assert.equal(JSON.parse(await readFile(path.join(run.dir,'provider-stop.json'),'utf8')).reason,'invalid_tool_json');
});

test('a valid first response has a single paid request and no correction',async t=>{
  const run=await setup(t,['{"label":"ok"}']);
  assert.equal((await run.call()).status,200);
  assert.equal(run.settlements.length,1);
  assert.equal(run.requests[0].messages.length,1);
});
