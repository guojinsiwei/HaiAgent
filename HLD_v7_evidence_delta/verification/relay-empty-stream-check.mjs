import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import test from 'node:test';
import {guardedFetch} from './provider-guard.mjs';

const endpoint = 'https://api.relaycore.cn/v1/messages';
const error = {type:'error',error:{type:'api_error',code:'upstream_stream_empty_output'}};
const frame = event => `event: ${event.type}\ndata: ${JSON.stringify(event)}\n\n`;
const sse = events => new Response(events.map(frame).join(''),{
  headers:{'content-type':'text/event-stream'}
});
const gateway = () => Response.json(error,{status:502});
const successful = () => sse([
  {type:'message_start',message:{id:'offline',type:'message',role:'assistant',model:'deepseek-flash',content:[],usage:{input_tokens:17,output_tokens:0}}},
  {type:'content_block_start',index:0,content_block:{type:'text',text:''}},
  {type:'content_block_delta',index:0,delta:{type:'text_delta',text:'The complete answer.'}},
  {type:'content_block_stop',index:0},
  {type:'message_delta',delta:{stop_reason:'end_turn',stop_sequence:null},usage:{output_tokens:6}},
  {type:'message_stop'}
]);

function run(t,responses, options={}) {
  const before=process.env.DSH_EXPECT_ENDPOINT;
  process.env.DSH_EXPECT_ENDPOINT=endpoint;
  t.after(()=>{
    if(before===undefined) delete process.env.DSH_EXPECT_ENDPOINT;
    else process.env.DSH_EXPECT_ENDPOINT=before;
  });
  const dir=mkdtempSync(join(tmpdir(),'relayguard-empty-'));
  t.after(()=>rmSync(dir,{recursive:true,force:true}));
  const leases=[],settled=[],physical=[];
  const budget={
    async reserve(){ const id='lease-'+(leases.length+1); leases.push(id); return id; },
    async settle(id,usage){settled.push([id,usage]);if(usage===null)throw Error('usage_unavailable');},
    async halt(){}
  };
  const fetch=guardedFetch(async (_url,init)=>{
    physical.push(init.body);
    const response=responses.shift();
    assert.ok(response,'unexpected physical retry');
    return response();
  },{directory:dir,budget,sleep:async()=>{},...options});
  return {
    fetch:()=>fetch(endpoint,{method:'POST',body:'{"messages":[]}' }),
    leases,settled,physical,
    records:()=>readFileSync(join(dir,'provider-events.jsonl'),'utf8').trim().split('\n').map(JSON.parse),
  };
}

for (const [name, make] of [['HTTP 200 terminal SSE',()=>sse([error])],['HTTP 502 JSON',gateway]]) {
  test(name+' recovers once on a fresh lease, after retaining the first charge',async t=>{
    const r=run(t,[make,successful]);
    assert.match(await (await r.fetch()).text(),/The complete answer/);
    assert.deepEqual(r.leases,['lease-1','lease-2']);
    assert.deepEqual(r.settled[0],['lease-1',null]);
    assert.equal(r.settled[1][0],'lease-2');
    assert.equal(r.settled[1][1].output_tokens,6);
    assert.deepEqual(r.physical,['{"messages":[]}','{"messages":[]}']);
    const events=r.records();
    assert.ok(events.findIndex(x=>x.event==='uncertain_transport_retained')<events.findIndex(x=>x.event==='relaycore_stream_recovery'));
    assert.equal(events.find(x=>x.event==='relaycore_stream_recovery').tools_delivered,0);
  });
}

test('repeated empty output keeps both unknown charges and stops after one recovery',async t=>{
  const r=run(t,[()=>sse([error]),gateway,successful]);
  await assert.rejects(r.fetch(),/usage_unavailable/);
  assert.deepEqual(r.settled,[['lease-1',null],['lease-2',null]]);
  assert.equal(r.physical.length,2);
  assert.equal(r.records().filter(x=>x.event==='relaycore_stream_recovery').length,1);
});

test('an unrelated 502 or an SSE error following a terminal event cannot use the exception',async t=>{
  for(const make of [
    ()=>Response.json({error:{code:'not_the_recorded_failure'}},{status:502}),
    ()=>sse([{type:'message_stop'},error])
  ]) {
    const r=run(t,[make,successful]);
    await assert.rejects(r.fetch(),/usage_unavailable/);
    assert.equal(r.physical.length,1);
    assert.deepEqual(r.settled,[['lease-1',null]]);
  }
});
