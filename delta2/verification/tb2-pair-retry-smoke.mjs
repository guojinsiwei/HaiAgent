import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync, rmSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {guardedFetch} from './provider-guard.mjs';
import {deadline} from './deadline.mjs';

process.env.DSH_EXPECT_ENDPOINT = 'https://api.relaycore.cn/v1/messages';
const receipt = {type:'tool_result', tool_use_id:'toolu_previous', content:'existing receipt'};
const wire = JSON.stringify({model:'deepseek-flash',max_tokens:1024,tools:[{name:'read'}],
  messages:[{role:'user',content:[receipt]}]});
const frame = value => 'data: '+JSON.stringify(value)+'\n\n';
const sse = rows => new Response(rows.map(frame).join(''), {headers:{'content-type':'text/event-stream'}});
const success = () => sse([
  {type:'message_start',message:{role:'assistant',usage:{input_tokens:7,output_tokens:0}}},
  {type:'content_block_start',index:0,content_block:{type:'text',text:''}},
  {type:'content_block_delta',index:0,delta:{type:'text_delta',text:'ok'}},
  {type:'content_block_stop',index:0},
  {type:'message_delta',delta:{stop_reason:'end_turn'},usage:{output_tokens:2}},
  {type:'message_stop'}
]);
const invalid = () => sse([{type:'error',error:{code:'upstream_stream_invalid_tool_arguments'}}]);
const gateway = () => new Response('<html>Bad Gateway</html>',{status:502,headers:{'content-type':'text/html'}});
const rejection = () => new Response(JSON.stringify({error:{code:'unknown_model'}}),
  {status:400,headers:{'content-type':'application/json'}});

async function run(fail, rewritten, rejected = false, repeats = 1) {
  const directory = mkdtempSync(join(tmpdir(),'delta2-relay-smoke-'));
  const bodies = [], usage = [];
  let calls = 0, now = 0, leases = 0;
  const read = guardedFetch((url,init)=>{
    bodies.push(JSON.parse(init.body));
    return Promise.resolve(calls++ < repeats ? fail() : success());
  },{directory,clock:()=>now,sleep:ms=>{now+=ms;},timeoutMs:3000,idleTimeoutMs:1000,budget:{
    reserve:async()=>String(++leases),
    settle:async(lease,use)=>{usage.push([lease,use]);if(use===null)throw Error('usage_unavailable');},
    halt:async()=>{}
  }});
  try {
    if (rejected) {
      await assert.rejects(read(process.env.DSH_EXPECT_ENDPOINT,{body:wire}));
      assert.equal(calls,1);
      return;
    }
    const res=await read(process.env.DSH_EXPECT_ENDPOINT,{body:wire});
    assert.match(await res.text(),/message_stop/);
    assert.equal(calls,repeats+1);
    assert.equal(leases,repeats+1);
    assert.deepEqual(usage.slice(0,repeats),Array.from({length:repeats},(_,i)=>[String(i+1),null]));
    assert.deepEqual(usage.at(-1),[String(repeats+1),{input_tokens:7,output_tokens:2}]);
    assert.deepEqual(bodies[0].messages[0].content,[receipt]);
    const next = bodies.at(-1).messages[0].content;
    assert.deepEqual(next[0],receipt);
    assert.equal(next.length,rewritten?2:1);
    if (rewritten) assert.match(next[1].text,/short, valid JSON/);
    assert.equal((readFileSync(join(directory,'provider-events.jsonl'),'utf8').match(/relaycore_compact_tool_retry/g)||[]).length,rewritten?1:0);
  } finally {rmSync(directory,{recursive:true,force:true});}
}

await run(invalid,true,false,2);
await run(gateway,false);
await run(rejection,false,true);
const timer = deadline({pid:-1},null,()=>assert.fail('an unbounded solver must not hit an elapsed-time deadline'));
await new Promise(resolve=>setTimeout(resolve,30));
assert.equal(timer.expired,false);
timer.finish();
console.log('4 zero-model transport/deadline checks passed');
