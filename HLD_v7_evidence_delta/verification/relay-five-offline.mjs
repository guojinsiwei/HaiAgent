import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {guardedFetch} from './provider-guard.mjs';
import {takeImplementationReminder} from '../hld-old/src/review-policy.mjs';

test('an unchanged implementation advisory with open gaps grants one action reminder', () => {
  const rejection={reason:'repair_implementation'};
  assert.equal(takeImplementationReminder(rejection,[]),false);
  assert.equal(takeImplementationReminder(rejection,[{id:'Gap-1'}]),true);
  assert.equal(takeImplementationReminder(rejection,[{id:'Gap-1'}]),false);
  assert.equal(takeImplementationReminder({reason:'repair_check'},[{id:'Gap-1'}]),false);
});

test('two empty 502s and an idle transport request recover from the exact tool checkpoint', async t => {
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-five-'));
  t.after(()=>fs.rmSync(root,{recursive:true}));
  const endpoint='https://api.relaycore.cn/v1/messages';
  const prior=process.env.DSH_EXPECT_ENDPOINT;
  process.env.DSH_EXPECT_ENDPOINT=endpoint;
  t.after(()=>{if(prior===undefined) delete process.env.DSH_EXPECT_ENDPOINT; else process.env.DSH_EXPECT_ENDPOINT=prior;});
  const settled=[];
  const bodies=[];
  let clock=0;
  const success=[
    {type:'message_start',message:{usage:{input_tokens:18,output_tokens:0}}},
    {type:'content_block_start',index:0,content_block:{type:'text',text:'fixture complete'}},
    {type:'content_block_stop',index:0},
    {type:'message_delta',delta:{stop_reason:'end_turn'},usage:{output_tokens:9}},
    {type:'message_stop'}
  ].map(e=>'data: '+JSON.stringify(e)+'\n\n').join('');
  const guarded=guardedFetch(async (url, request)=>{
    bodies.push(request.body);
    if(bodies.length<3) return new Response(JSON.stringify({error:{code:'upstream_stream_empty_output'}}),{status:502});
    if(bodies.length===3) throw Object.assign(Error('idle'),{code:'PROVIDER_IDLE_TIMEOUT'});
    return new Response(success,{headers:{'content-type':'text/event-stream'}});
  },{directory:root,clock:()=>clock,sleep:async ms=>{clock+=ms;},
    budget:{reserve:async()=>String(bodies.length+1),settle:async (id,value)=>settled.push([id,value]),halt:async()=>{}}});
  const body=JSON.stringify({model:'deepseek-flash',max_tokens:16384,
    messages:[{role:'user',content:[{type:'tool_result',tool_use_id:'fixture-committed',content:'committed result'}]}]});
  const r=await guarded(endpoint,{body});
  assert.equal(await r.text(),success);
  assert.deepEqual(bodies,[body,body,body,body]);
  assert.deepEqual(settled.map(([id,usage])=>[id,Boolean(usage)]),[['1',false],['2',false],['3',false],['4',true]]);
  const journal=fs.readFileSync(path.join(root,'provider-events.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
  assert.equal(journal.filter(e=>e.event==='checkpoint_resume').length,3);
  assert.equal(new Set(journal.filter(e=>e.event==='request').map(e=>e.checkpoint_id)).size,1);
  assert.match(fs.readFileSync('/runtime/kz/route.patch.yml','utf8'),/streamIdleTimeoutMs: 1800000/);
});
