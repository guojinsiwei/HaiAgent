import assert from 'node:assert/strict';
import {completedStream,model} from './infra/pair-stream.mjs';
import './infra/pair-responses.mjs';

const window={start:Date.UTC(2026,11,17,7,0),headers:Date.UTC(2026,11,17,7,1)};
const temp='resp-20261217070030250'+'2'.repeat(10)+'A'.repeat(12);
const id='resp_'+'b'.repeat(50);
const created={type:'response.created',response:{id:temp,status:'in_progress',output:[],model}};
const reason={type:'reasoning',id:'r',summary:[]};
const tool={type:'function_call',name:'read',call_id:'c',id:'f',arguments:'{"file":"demo"}'};
const msg={type:'message',role:'assistant',id:'m',content:[{type:'output_text',text:'plan'}]};
const add=(item,output_index=0)=>({type:'response.output_item.added',item,output_index});
const done=(item,output_index=0)=>({type:'response.output_item.done',item,output_index});
const thought=[add(reason),done(reason)];
const finish=(...output)=>({type:'response.completed',response:{id,status:'completed',model,output,
  usage:{input_tokens:7,output_tokens:5,total_tokens:12}}});
const delta={type:'response.output_text.delta',item_id:'m',output_index:1,delta:'plan'};
const parse=events=>completedStream(new Response(events.map(e=>'data: '+JSON.stringify(e)+'\r\n\r\n')
    .join(''),{headers:{'content-type':'text/event-stream'}}),()=>{},window);
const output=r=>r.body.trim().split('\n\n').map(x=>JSON.parse(x.split('\ndata: ')[1]));
const words=await parse([created,...thought,add(msg,1),delta,done(msg,1),finish(msg)]);
assert.equal(words.binding.kind,'message');
assert.equal(output(words).filter(x=>x.type==='response.output_text.delta').map(x=>x.delta).join(''),'plan');
assert.deepEqual(output(words).at(-1),{...finish(msg),sequence_number:output(words).length-1});
const call=await parse([created,...thought,add(tool),done(tool),finish(reason,tool)]);
assert.equal(call.binding.fixIndex,true);
assert.deepEqual(output(call).filter(x=>x.item?.type==='function_call').map(x=>x.item),[tool]);
assert.equal(output(call).find(x=>x.item?.type==='function_call').output_index,1);
assert.deepEqual(call.usage,words.usage);
const normal=await parse([{...created,response:{...created.response,id}},add(msg),delta,done(msg),finish(msg)]);
assert.equal(normal.binding,undefined);
assert.equal(normal.reject,null);
for (const broken of [
  [created,add(msg),{...delta,delta:'unknown'},done(msg),finish(msg)],
  [created,add(msg),done({...msg,content:[]}),finish(msg)],
  [created,add(msg),delta,done(msg),add(tool),done(tool),finish(tool)],
  [created,add(tool),done({...tool,call_id:'other'}),finish(tool)],
  [created,add(tool),done(tool),finish({...tool,arguments:'{"file":"different"}'})],
  [created,add(tool),done(tool),finish({...tool,arguments:'not json'})],
  [created,...thought,add(tool),done(tool),finish({...tool,id:'f2'})],
  [created,...thought,add(tool),done(tool),finish({...tool,name:'other'})],
  [created,...thought,add(tool),done(tool),finish(tool,{...tool,id:'f2',call_id:'c2'})],
  [created,add(msg),{...delta,response_id:'another'},done(msg),finish(msg)],
  [created,add(msg),{type:'response.refusal.delta'},done(msg),finish(msg)],
  [created,add(msg),done(msg),finish({...msg,content:[{type:'refusal'}]})],
]) {
  const r=await parse(broken);
  assert.ok(r.reject);
  assert.equal(r.body,null);
}
await assert.rejects(parse([created,{type:'response.failed',response:{id,status:'failed',model,
  error:{code:'server_error'}}}]),/failed_missing_usage/);
console.log('PASS G2 text, reasoning, unique call, index collision, mismatches, policy and billing');
