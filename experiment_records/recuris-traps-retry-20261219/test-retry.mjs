// Offline fixture. Unequal provisional and final commands must never be delivered.
import assert from 'node:assert/strict';
import * as fs from 'node:fs';
import {join} from 'node:path';
import {pathToFileURL} from 'node:url';
const [worker,reader,root]=process.argv.slice(2);
const {model,endpoint,gptRequestScope,createResponsesGuard}=await import(pathToFileURL(worker));
const {readTransport}=await import(pathToFileURL(reader));
const peer='86.53.207.207';
const ingress={endpoint,peer,host:new URL(endpoint).hostname,utc:new Date().toISOString(),
  tls:'TLSv1.3',http_head:200,fallback:false,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer].map(source=>({country:'GB',city:'London',source}))};
const key='fixture-credential-only-9d18';
const make=(n,ok)=>{
  const id='resp_'+n,item_id='fc_'+n,call_id='call_'+n;
  const args=JSON.stringify({command:ok?'echo fixture-clean':'echo quarantined'});
  const item={type:'function_call',id:item_id,name:'bash',arguments:args,call_id};
  const final={id,model,status:'completed',output:[item],usage:{input_tokens:60,output_tokens:7,total_tokens:67}};
  const events=[
    {type:'response.created',response:{id,model,status:'in_progress'}},
    {type:'response.output_item.added',output_index:0,item:{...item,arguments:''}},
    {type:'response.function_call_arguments.delta',output_index:0,item_id,delta:ok?args:'{"command":"echo provisional"}'},
    {type:'response.function_call_arguments.done',output_index:0,item_id,arguments:args},
    {type:'response.output_item.done',output_index:0,item},
    {type:'response.completed',response:final}];
  return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),{status:200,headers:{'Content-Type':'text/event-stream'}});
};
async function testOne(name,failures,maxRequests,role,error,billed){
 const directory=join(root,name);
 fs.mkdirSync(directory);
 let n=0,paid=0;
 const budget={reserve:async()=>('attempt-'+(++n)),settle:async(lease,usage)=>{assert.equal(lease,'attempt-'+n);assert.equal(usage.output_tokens,7);paid++;}};
 const proxy={peer,endpoint,fallback:false,post:async()=>make(n,n>failures)};
 const call=createResponsesGuard({directory,experiment:'fixture',task:'fixture',arm:'parent',key,budget,ingress,proxy,maxRequests});
 const request=gptRequestScope.run({role,number:9},()=>call(endpoint,{method:'POST',signal:new AbortController().signal,headers:{authorization:'Bearer '+key},
   body:JSON.stringify({model,stream:true,max_output_tokens:512,input:'fixture',tools:[{type:'function',name:'bash'}]})}));
 if(error)await assert.rejects(request,new RegExp(error));
 else{
    const reply=await (await request).text();
    assert.ok(reply.includes('fixture-clean')&&!reply.includes('quarantined')&&!reply.includes('provisional'));
 }
 assert.equal(n,billed);assert.equal(paid,billed);
 const events=fs.readFileSync(join(directory,'provider-events.jsonl'),'utf8').trim().split('\n').map(l=>JSON.parse(l));
 assert.equal(events.filter(e=>e.event==='release').length,error?0:1);
 assert.equal(events.filter(e=>e.event==='llm_identity').length,billed);
 const t=readTransport(directory);
 assert.equal(t.requests,billed);assert.equal(t.tokens,67*billed);assert.equal(t.ok,!error);assert.equal(t.retries,billed-1);
 if(!error&&failures===2){
   events.find(e=>e.event==='stream_retry'&&e.next_attempt===2).output_delivered=true;
   fs.writeFileSync(join(directory,'provider-events.jsonl'),events.map(e=>JSON.stringify(e)).join('\n')+'\n');
   assert.throws(()=>readTransport(directory),/invalid_retry_receipt/);
 }
 console.log('PASS',name,n,paid,error?0:1);
}
await testOne('immediate',0,400,'solver',null,1);
await testOne('two-rejections-and-clean',2,400,'solver',null,3);
await testOne('never-release',9,400,'solver','invalid_gpt_tool_arguments',4);
await testOne('obey-physical-limit',4,2,'solver','physical_request_limit',2);
await testOne('other-role-unchanged',3,400,'recuris_initialize','invalid_gpt_tool_arguments',2);
