import assert from 'node:assert/strict';
import {mkdtempSync, readFileSync} from 'node:fs';
import {completedStream, model} from './infra/pair-stream.mjs';
import {createResponsesGuard, endpoint, gptRequestScope} from './infra/pair-responses.mjs';

const start=Date.UTC(2026,11,17,7), window={start,headers:start+10000};
const created=(date=start)=>({type:'response.created',response:{model,status:'in_progress',
  id:'resp-'+new Date(date).toISOString().replace(/\D/g,'')+'2'.repeat(10)+'A'.repeat(12),output:[]}});
const final=(...output)=>({type:'response.completed',response:{id:'resp_'+'b'.repeat(50),
  model,status:'completed',output,usage:{input_tokens:5,output_tokens:2,total_tokens:7}}});
const msg={id:'placeholder',type:'message',role:'assistant',content:[]};
const tool={id:'t',type:'function_call',name:'read',call_id:'c',arguments:'{}'};
const add=(item,output_index=1)=>({type:'response.output_item.added',item,output_index});
const done=(item,output_index=1)=>({type:'response.output_item.done',item,output_index});
const empty=[add({...msg,status:'in_progress'}),done({...msg,status:'completed'})];
const call=[add(tool,0),done(tool,0),final(tool)];
const wire=(...rows)=>new Response(rows.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),
  {headers:{'content-type':'text/event-stream'}});
const parse=(events,delivery=call)=>completedStream(wire(created(),...events,...delivery),()=>{},window);
const ok=await parse(empty);
assert.equal(ok.reject,null);
assert.equal(ok.binding.kind,'function_call');
assert.equal(ok.body.includes(msg.id),false);
assert.equal(ok.body.match(/"type":"response.output_item.done"/g).length,1);
assert.deepEqual(ok.extraItems,{count:1,messages:1,calls:0,has_delta:false});
const delta={type:'response.output_text.delta',item_id:msg.id,output_index:1,delta:''};
const extra={...msg,content:[{type:'output_text',text:'do not drop'}]};
for(const events of [
  [add(msg)], [done(msg)], [add(msg),done(msg,2)], [add(msg,0),done(msg,0)],
  [add(msg),delta,done(msg)], [add(msg),{...delta,delta:'text'},done(msg)],
  [add(msg),{...delta,type:'response.output_text.done',text:'text'},done(msg)],
  [add(extra),done(msg)], [add(msg),done(extra)], [add(msg),done({...msg,role:'user'})],
  [add(msg),done({...msg,status:'incomplete'})], [add(msg),done({...msg,refusal:'stop'})],
  [add(msg),done({...msg,content:[{type:'refusal'}]})],
  [...empty,add({...msg,id:'another'},2),done({...msg,id:'another'},2)],
  [add({...tool,id:'x'}),done({...tool,id:'x'})],
]) {
  const r=await parse(events);
  assert.ok(r.reject);
  assert.equal(r.body,null);
}
assert.equal((await parse([add(msg),delta,done(msg)])).extraItems.has_delta,true);
for(const bad of [final({...tool,arguments:'{"changed":1}'}),final({...tool,id:'another'}),
                  final(tool,{...tool,id:'y',call_id:'other'}),final({...tool,arguments:'oops'})]){
  assert.ok((await parse(empty,[...call.slice(0,2),bad])).reject);
}
// No network, no model. Use the genuine metering and retry guard against a local fake.
async function trial(missing){
  const directory=mkdtempSync('./wire11-'), peer='192.0.2.1', key='fixture';
  const ingress={endpoint,peer,host:new URL(endpoint).hostname,fallback:false,utc:new Date().toISOString(),
    tls:'TLSv1.3',http_head:404,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer]
      .map(source=>({source,country:'GB',city:'London'}))};
  const posts=[],settlements=[];
  const proxy={peer,endpoint,fallback:false,post:async()=>{
    const now=Date.now();
    posts.push(now);
    const end=final(tool);
    if(missing)delete end.response.usage;
    return wire(created(now),add(extra),done(extra),...call.slice(0,2),end);
  }};
  const budget={reserve:async()=>String(posts.length+1),settle:async(l,u)=>settlements.push([l,u,Date.now()])};
  const guard=createResponsesGuard({directory,experiment:'test',task:'demo',arm:'native',key,ingress,budget,proxy});
  await assert.rejects(gptRequestScope.run({role:'solver',number:1},()=>guard(endpoint,
    {method:'POST',headers:{authorization:'Bearer '+key},body:JSON.stringify({model,max_output_tokens:100,
      stream:true,input:[],tools:[{type:'function',name:'read'}]})})),missing?/usage/:/gpt_response_id_changed/);
  const rows=readFileSync(directory+'/provider-events.jsonl','utf8').trim().split('\n').map(s=>JSON.parse(s));
  assert.equal(posts.length,missing?1:2);
  assert.equal(rows.filter(e=>e.event==='release').length,0);
  assert.equal(rows.filter(e=>e.event==='stream_retry').length,missing?0:1);
  assert.equal(rows.filter(e=>e.event==='settlement_accepted').length,missing?0:2);
  if(!missing){
    assert.ok(posts[1]-settlements[0][2]>=4900);
    assert.deepEqual(rows.find(e=>e.event==='response').extra_items,ok.extraItems);
    assert.ok(!JSON.stringify(rows).includes('do not drop'));
  }
}
await trial(true);
await trial(false);
console.log('PASS R11 empty envelope, tool integrity, no unmetered replay, one delayed retry');
