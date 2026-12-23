import assert from 'node:assert/strict';
import {completedStream,model} from './infra/pair-stream.mjs';
import './infra/pair-responses.mjs';

const timing={start:Date.UTC(2026,11,17,3,0),headers:Date.UTC(2026,11,17,3,2)};
const temp='resp-20261217030146372'+'7'.repeat(10)+'A'.repeat(12);
const real='resp_'+'a'.repeat(50);
const tool={type:'function_call',id:'f1',call_id:'c1',name:'read',arguments:'{"file":"demo"}'};
const provision={type:'response.created',response:{id:temp,model,status:'in_progress',output:[]}};
const start={type:'response.output_item.added',item:{...tool,arguments:''},output_index:0};
const end={type:'response.output_item.done',item:tool,output_index:0};
const final={type:'response.completed',response:{id:real,model,status:'completed',output:[tool],
  usage:{input_tokens:20,output_tokens:10,total_tokens:30}}};
const evt=[provision,start,end,final];
const read=(events,window=timing)=>completedStream(new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),
  {headers:{'content-type':'text/event-stream'}}),()=>{},window);
const ok=await read(evt);
assert.equal(ok.reject,null);
assert.equal(ok.binding.provisional,temp);
assert.equal(ok.binding.canonical,real);
assert.equal(ok.usage.output_tokens,10);
assert.equal((ok.body.match(/"type":"response.output_item.done"/g)||[]).length,1);
const same=await read([{...provision,response:{...provision.response,id:real}},start,end,final]);
assert.equal(same.reject,null);
assert.equal(same.binding,undefined);
const message={id:'m1',type:'message',content:[{type:'output_text',text:'sample'}]};
const text=await read([provision,{...start,item:message},{...end,item:message},
  {...final,response:{...final.response,output:[message]}}]);
assert.equal(text.binding.items,1);
for(const stream of [
    [{...provision,response:{...provision.response,id:'resp_'+'b'.repeat(50)}},start,end,final],
    [{...provision,response:{...provision.response,output:[tool]}},start,end,final],
    [provision,start,end,{...final,response:{...final.response,model:'other'}}],
    [provision,start,end,{...final,response:{...final.response,output:[{...tool,arguments:'{}'}]}}],
    [provision,start,end,{...final,response:{...final.response,output:[tool,message]}}],
    [provision,start,{...end,item:{...tool,id:'wrong'}},final],
    [provision,{...provision,response:{...provision.response,id:'resp_'+'e'.repeat(50)}},start,end,final]
]) {
  const r=await read(stream);
  assert.ok(r.reject);
  assert.equal(r.body,null);
}
assert.equal((await read(evt,{...timing,headers:timing.start})).reject,'gpt_response_id_changed');
await assert.rejects(read(evt.slice(0,3)),/missing_final_receipt/);
await assert.rejects(read([provision,{type:'error',error:{code:'upstream_error'}}]),/responses_error_event/);
await assert.rejects(read([...evt.slice(0,3),{...final,response:{...final.response,usage:null}}]),/usage/);
console.log('PASS response ID, output binding, model, usage and damaged streams');
