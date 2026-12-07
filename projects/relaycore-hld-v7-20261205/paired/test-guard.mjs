// Usage: node test-guard.mjs <runtime directory containing the three modules>
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdirSync, mkdtempSync, readFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join, resolve} from 'node:path';
import {pathToFileURL} from 'node:url';

const endpoint='https://api.relaycore.cn/v1/messages';
const modules=resolve(process.argv[2]);
const hashes={
  'provider-guard.mjs':'cbc41f4bc2189f779cd48c0cc78faa882950d5c9b9baf64ab95c628b85d987e3',
  'messages-protocol.mjs':'0f2f609fc02d90cf6f2f0dab90b60ce4b52e5bbc0c65c11f08d8c890b60f1c69',
  'spending-client.mjs':'5f355d6d6a94d7ab4ae829da7a1d79ef630307481a3c4e8e29b1debea723bd3f'
};
for(const [name,hash] of Object.entries(hashes)) {
  assert.equal(createHash('sha256').update(readFileSync(join(modules,name))).digest('hex'),hash,name);
}
const {guardedFetch}=await import(pathToFileURL(join(modules,'provider-guard.mjs')));
process.env.DSH_EXPECT_ENDPOINT=endpoint;
const root=mkdtempSync(join(tmpdir(),'relaycore-pair-guard-'));
const frame=event=>'data: '+JSON.stringify(event)+'\n\n';
const response=(events,status=200)=>new Response(events.map(frame).join(''),{
  status,headers:{'content-type':'text/event-stream'}
});
const start={type:'message_start',message:{usage:{input_tokens:8,output_tokens:0}}};
const partialTool=[
  start,{type:'content_block_start',index:0,content_block:{type:'tool_use',id:'bad-tool',name:'lookup',input:{}}},
  {type:'content_block_delta',index:0,delta:{type:'input_json_delta',partial_json:'{"query":'}}
];
const error=(code,extra={})=>({type:'error',error:{code,...extra}});
const good=()=>response([
  start,{type:'content_block_start',index:0,content_block:{type:'text',text:'accepted-one'}},
  {type:'content_block_stop',index:0},{type:'message_delta',delta:{stop_reason:'end_turn'},usage:{output_tokens:4}},
  {type:'message_stop'}
]);
let serial=0;
function make(replies,{maxAttempts=3,maxCalls=Infinity}={}) {
  const dir=join(root,'case-'+ ++serial);
  mkdirSync(dir);
  let now=1000,transmissions=0;
  const leases=[],settlements=[];
  const body=JSON.stringify({model:'deepseek-flash',temperature:0,max_tokens:16384,stream:true,thinking:{type:'disabled'},messages:[{role:'user',content:'Fixture'}]});
  const fetch=guardedFetch(async(url,init)=>{
    assert.equal(url,endpoint); assert.equal(init.body,body); assert.ok(transmissions<replies.length);
    return replies[transmissions++];
  },{
    directory:dir,maxAttempts,clock:()=>now,sleep:async ms=>{now+=ms;},
    budget:{
      async reserve(url,init) {
        assert.equal(url,endpoint);assert.equal(init.body,body);
        if(leases.length>=maxCalls)throw Error('per_task_request_limit');
        leases.push('L'+leases.length);
        return leases.at(-1);
      },
      async settle(id,usage) {
        assert.ok(leases.includes(id));assert.ok(!settlements.some(x=>x[0]===id));
        settlements.push([id,usage]);
        if(!usage)throw Error('usage_unavailable');
      },
      async halt() {}
    }
  });
  return {
    call:()=>fetch(endpoint,{body}),settlements,
    recoveries:()=>readFileSync(join(dir,'provider-events.jsonl'),'utf8').trim().split('\n').map(JSON.parse)
      .filter(row=>row.event==='relaycore_stream_recovery'),
    sends:()=>transmissions
  };
}
let checks=0;
for(const code of ['upstream_reasoning_only','upstream_stream_invalid_tool_arguments','upstream_stream_error']) {
  const f=make([response([...partialTool,error(code)]),good()]);
  const wire=await (await f.call()).text();
  assert.ok(wire.includes('accepted-one')&&!wire.includes('bad-tool'));
  assert.equal(f.sends(),2);assert.deepEqual(f.settlements[0],['L0',null]);
  assert.deepEqual(f.settlements[1],['L1',{input_tokens:8,output_tokens:4}]);
  assert.deepEqual(f.recoveries().map(r=>[r.code,r.tools_delivered]),[[code,0]]);
  checks++;
}
const known='upstream_reasoning_only';
for(const bad of [
  response([error('unrecognized')]), response([error(known)],403),
  response([error(known,{message:'no usable token plan quota'})]),
  response([error(known),error(known)]),response([error(known),{type:'message_stop'}]),
  response([error(known+'!')])
]) {
  const f=make([bad]);
  await assert.rejects(f.call());assert.equal(f.sends(),1);assert.equal(f.recoveries().length,0);
  assert.deepEqual(f.settlements,[['L0',null]]);checks++;
}
{
  const f=make([response([error(known)]),good(),response([error(known)])]);
  await f.call();await assert.rejects(f.call());
  assert.equal(f.sends(),3);assert.equal(f.recoveries().length,1);assert.deepEqual(f.settlements.at(-1),['L2',null]);checks++;
}
for(const limit of [{maxAttempts:1},{maxCalls:1}]) {
  const f=make([response([error(known)])],limit);
  await assert.rejects(f.call());assert.equal(f.sends(),1);assert.deepEqual(f.settlements,[['L0',null]]);checks++;
}
console.log(JSON.stringify({passed:checks,failed:0,paid_calls:0,hashes}));
