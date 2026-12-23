// Run in a prepared worker directory containing infra/pair-{stream,responses}.mjs.
// The proxy and budget are in-process fakes. No HTTP, SDK or task execution.
import assert from 'node:assert/strict';
import {mkdtempSync,readFileSync} from 'node:fs';
import {createResponsesGuard,endpoint,model,gptRequestScope} from './infra/pair-responses.mjs';

const peer='192.0.2.1', key='fixture', token={input_tokens:6,output_tokens:1,total_tokens:7};
const ingress={endpoint,peer,host:new URL(endpoint).hostname,fallback:false,utc:new Date().toISOString(),
    tls:'TLSv1.3',http_head:404,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer]
      .map(source=>({source,country:'GB',city:'London'}))};
const frame=(type,x)=>'data: '+JSON.stringify({type,response:{id:'resp_test',model,output:[],...x}})+'\n\n';
const stream=body=>new Response(body,{headers:{'x-request-id':'req_test','content-type':'text/event-stream'}});
const failure=(code,usage,message='unavailable')=>()=>stream(
  frame('response.created',{status:'in_progress'})+
  frame('response.failed',{usage,status:'failed',error:{message,code}}));
const ok=()=>stream(frame('response.completed',{status:'completed',usage:token}));
async function test(reply,expected,category,allowRetry=false,role='solver'){
  const directory=mkdtempSync('./aw-contract-'), posts=[],settlements=[];
  const budget={reserve:async()=>String(posts.length+1),settle:async(l,u)=>settlements.push([l,u])};
  const proxy={peer,endpoint,fallback:false,post:async({body})=>{
    posts.push(body);
    return posts.length===1?reply():ok();
  }};
  const guard=createResponsesGuard({directory,experiment:'test',task:'appworld:demo',arm:'parent',
    key,ingress,budget,proxy});
  const call=()=>gptRequestScope.run({role,number:1},()=>guard(endpoint,
    {method:'POST',headers:{authorization:'Bearer '+key},body:JSON.stringify({model,max_output_tokens:100,
    stream:true,input:[],tools:[{type:'function',name:'read'}]})}));
  if(allowRetry){
    assert.equal((await call()).status,200);
    assert.deepEqual(posts,[posts[0],posts[0]]);
  }else{
    await assert.rejects(call(),{message:expected});
    await assert.rejects(call(),{message:'gpt_request_admission_closed'});
    assert.deepEqual(settlements,[['1',null]]);
  }
  const rows=readFileSync(directory+'/provider-events.jsonl','utf8').trim().split('\n').map(s=>JSON.parse(s));
  const by=event=>rows.filter(x=>x.event===event);
  assert.equal(by('request').length,allowRetry?2:1);
  assert.equal(by('response')[0].code,expected);
  assert.equal(by('response')[0].provider_cause,category);
  assert.equal(by('stream_retry').length,allowRetry?1:0);
  assert.equal(by('release').length,allowRetry?1:0);
  assert.equal(by('settlement_accepted').length,allowRetry?2:0);
  assert.equal(by('reconciliation_required').length,allowRetry?0:1);
  assert.equal(by('llm_identity').length,posts.length);
  assert.equal(by('request')[0].role,role);
  if(expected==='gpt_policy_refusal')
    assert.equal(JSON.parse(readFileSync(directory+'/provider-stop.json')).kind,'policy');
}
await test(failure('invalid_prompt',null,'Request rejected by content policy'),'gpt_policy_refusal','policy_refusal');
await test(failure('upstream_error'),'gpt_upstream_error_missing_usage','upstream_error',false,'compaction');
await test(failure('server_error'),'gpt_server_error_missing_usage','server_error');
await test(()=>new Response(JSON.stringify({error:{message:'unavailable'}}),{status:502}),'gpt_http_502','gateway_502');
await test(failure('upstream_error',token),'gpt_failed_transient_metered','upstream_error',true);
console.log('PASS AppWorld four unmetered stops, refusal, one billed retry and release');
