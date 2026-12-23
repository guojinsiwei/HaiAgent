import test from 'node:test';
import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { join } from 'node:path';
import { appendFileSync, mkdtempDisposableSync, readFileSync, writeFileSync } from 'node:fs';
import { createResponsesGuard, endpoint, model, gptRequestScope, readTransport } from './responses.mjs';

const usage = {input_tokens:30,input_tokens_details:{cached_tokens:10,cache_write_tokens:5},
  output_tokens:4,total_tokens:34};
const complete = (extra={}) => ({type:'response.completed',response:{id:'r',model,status:'completed',output:[],usage,...extra}});
const failed = {type:'response.failed',response:{id:'r',model,status:'failed',usage,output:[],error:{code:'server_error'}}};
const tool = {id:'tool',name:'fake',call_id:'call',type:'function_call',arguments:'{}'};
const done = {type:'response.output_item.done',item:tool};
const created = {type:'response.created', response:{id:'r',model}};
const wire = (...events) => new Response(new ReadableStream({start(c) {
  const data=events.map((e,i)=>'data: '+(typeof e==='string'?e:JSON.stringify(e))+['\r\n\r\n','\n\n','\r\r'][i%3]).join('');
  for (const byte of Buffer.from(data)) c.enqueue(Uint8Array.of(byte));
  c.close();
}}),{headers:{'content-type':'text/event-stream','x-model-version':'v1','x-request-id':'request-1'}});

function setup(t, ...replies) {
  const tmp=mkdtempDisposableSync(fileURLToPath(new URL('./receipt-',import.meta.url)));
  t.after(()=>tmp.remove());
  const directory=tmp.path, key='fixture-key', peer='192.0.2.1';
  const ingress={endpoint,peer,host:new URL(endpoint).hostname,fallback:false,utc:new Date().toISOString(),
    tls:'TLSv1.3',http_head:404,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer]
      .map(source=>({source,country:'CN',city:'Guangzhou'}))};
  const sent=[],charged=[];
  const proxy={endpoint,peer,fallback:false,post:async req=>{
    assert.equal(req.peer,peer);
    assert.equal(req.redirect,'error');
    sent.push(JSON.parse(req.body));
    return replies[sent.length-1];
  }};
  let count=0;
  const budget={reserve:async()=>String(++count),settle:async(lease,u)=>charged.push([lease,u])};
  const config={directory,experiment:'test',task:'fake',arm:'fixed',proxy,ingress,budget,key};
  const call=createResponsesGuard(config);
  const invoke=(role='solver',signal,tools)=>gptRequestScope.run({role,number:1},()=>call(endpoint,
    {method:'POST',signal,headers:{authorization:'Bearer '+key},body:JSON.stringify({model,max_output_tokens:100,stream:true,input:[],tools})}));
  return {sent,charged,config,invoke,directory,audit:()=>readTransport(directory),
    events:()=>readFileSync(join(directory,'provider-events.jsonl'),'utf8')};
}

for(const mode of ['idle','cancel'])test(mode+' closes an unfinished stream without release or retry',async t=>{
  const r=setup(t),caller=new AbortController();
  const ready=Promise.withResolvers();
  let posts=0;
  r.config.proxy.post=async({signal})=>{
    posts++;
    return new Response(new ReadableStream({
      start(c) {
        signal.addEventListener('abort',()=>c.error(signal.reason),{once:true});
        c.enqueue(Buffer.from('data: '+JSON.stringify(created)+'\n\ndata: '+JSON.stringify(done)+'\n\n'));
      },
      pull(){ready.resolve();}
    },{highWaterMark:0}),{headers:{'content-type':'text/event-stream'}});
  };
  t.mock.timers.enable({apis:['setTimeout']});
  const result=r.invoke('semantic_planner',caller.signal);
  await ready.promise;
  if(mode==='idle')t.mock.timers.tick(360001);
  else caller.abort();
  await assert.rejects(result,mode==='idle'?/gpt_stream_idle_timeout/:/gpt_caller_cancelled/);
  await assert.rejects(r.invoke(),/admission_closed/);
  assert.equal(posts,1);
  assert.deepEqual(r.audit().unsettled,['1']);
  assert.match(r.events(),/"body_chunks":1/);
  assert.doesNotMatch(r.events(),/"release"/);
});

test('a late, metered final after a caller cancellation is accounted once and never released',async t=>{
  const r=setup(t),caller=new AbortController();
  r.config.proxy.post=async()=>{caller.abort();return wire(created,done,complete({output:[tool]}));};
  await assert.rejects(r.invoke('critic',caller.signal),/gpt_caller_cancelled/);
  assert.equal(r.charged.length,1);
  assert.deepEqual(r.audit().unsettled,[]);
  assert.equal(r.audit().ok,false);
  assert.doesNotMatch(r.events(),/"release"/);
});

test('same POST identity, settled before release, disjoint cache counters and mixed SSE boundaries',async t=>{
  const r=setup(t,wire(created,done,complete({output:[tool],model_snapshot:'2026-01-01',system_fingerprint:'f'})));
  const response=await r.invoke('semantic_planner',undefined,[{type:'function',name:'fake'}]);
  assert.deepEqual(r.charged,[['1',{input_tokens:15,output_tokens:4,cache_read_input_tokens:10,cache_creation_input_tokens:5}]]);
  assert.match(await response.text(),/response\.output_item.done/);
  const {ok,requests,tokens,versions}=r.audit();
  assert.deepEqual([ok,requests,tokens],[true,1,34]);
  assert.deepEqual(versions,[{role:'semantic_planner',requested:model,returned:model,endpoint,version:'v1',
    snapshot:'2026-01-01',fingerprint:'f',count:1}]);
  assert.match(r.events(),/request-1/);
  assert.equal(r.sent[0].reasoning.effort,'low');
  assert.throws(()=>createResponsesGuard(r.config),/already_used/);
});

test('retry only a metered transient failure without output, second attempt billed once',async t=>{
  const r=setup(t,wire(failed),wire(complete()));
  await r.invoke('critic');
  const {ok,tokens,requests}=r.audit();
  assert.deepEqual([ok,tokens,requests],[true,68,2]);
  assert.deepEqual(r.sent[0],r.sent[1]);
  assert.equal(r.charged.length,2);
  const bad=setup(t,wire(failed),wire(failed),wire(complete()));
  await assert.rejects(bad.invoke(),/gpt_failed_transient_metered/);
  assert.equal(bad.sent.length,2);
  assert.equal(bad.audit().ok,false);
});

for (const [name,events,known] of [
  ['truncated stream',[created,done],false],
  ['usage missing',[complete({usage:null})],false],
  ['cache exceeds input',[complete({usage:{...usage,input_tokens_details:{cached_tokens:40}}})],false],
  ['metered damaged output cannot replay',[created,'{',complete({output:[tool]})],true],
  ['mark first model conflict',[{type:'response.created',response:{id:'r',model:'other'}},complete()],true],
  ['response ID changed after tool',[created,done,complete({id:'other',output:[tool]})],true],
  ['corrupt frame after a tool',[created,done,'{',complete({output:[tool]})],true],
  ['tool delta conflicts with final',[{type:'response.function_call_arguments.delta',item_id:'tool',delta:'{"x":1}'},
    done,complete({output:[tool]})],true],
  ['different model',[complete({model:'other'})],true],
  ['transient failure after output',[done,failed],true],
]) test(name+' closes admission without handing DSH any tool',async t=>{
  const r=setup(t,wire(...events),wire(complete()));
  await assert.rejects(r.invoke());
  await assert.rejects(r.invoke(),/admission_closed/);
  const {ok,requests,tokens,unsettled}=r.audit();
  assert.deepEqual([ok,requests,tokens,unsettled],[false,1,known?34:0,known?[]:['1']]);
  assert.equal(r.sent.length,1);
  assert.doesNotMatch(r.events(),/"release"/);
});

test('HTTP errors recorded without credentials; no automatic rebilling',async t=>{
  const r=setup(t,Response.json({error:{message:'Error body token=unknownsecret Authorization: Bearer fixture-key'}},{status:400}));
  await assert.rejects(r.invoke(),/gpt_http_400/);
  assert.match(r.events(),/Error body/);
  assert.doesNotMatch(r.events(),/unknownsecret|fixture-key/);
  assert.equal(r.audit().ok,false);
});

test('route proof, proxy peer, disabled Monitor and missing lease fail before sending',async t=>{
  for (const change of [r=>r.config.ingress.origins[0].country='US',r=>r.config.proxy.fallback=true,
    r=>r.config.proxy.peer='192.0.2.2',r=>r.config.budget.reserve=async()=>null]) {
    const r=setup(t,wire(complete()));
    change(r);
    await assert.rejects(r.invoke(),/unverified_model_route|invalid_budget_lease/);
    assert.equal(r.sent.length,0);
  }
  const r=setup(t,wire(complete()));
  await assert.rejects(r.invoke('monitor'),/invalid_dsh_request_scope/);
  assert.equal(r.sent.length,0);
});

test('billing refusal blocks delivery; duplicate ledger receipts cannot inflate usage',async t=>{
  const bad=setup(t,wire(complete()));
  bad.config.budget.settle=async()=>{throw Error('denied');};
  await assert.rejects(bad.invoke(),/denied/);
  assert.equal(bad.audit().ok,false);
  assert.match(bad.events(),/settlement_unconfirmed/);
  const r=setup(t,wire(complete()));
  await r.invoke();
  appendFileSync(join(r.directory,'provider-events.jsonl'),r.events());
  assert.throws(r.audit,/duplicate_lease/);
});

test('metered recovery consumes a physical request slot',async t=>{
  const r=setup(t,wire(failed),wire(complete()));
  const folder=mkdtempDisposableSync(fileURLToPath(new URL('./cap-',import.meta.url)));
  t.after(()=>folder.remove());
  const call=createResponsesGuard({...r.config,directory:folder.path,maxRequests:1});
  await assert.rejects(gptRequestScope.run({role:'solver',number:1},()=>call(endpoint,
    {method:'POST',headers:{authorization:'Bearer '+r.config.key},
      body:JSON.stringify({model,max_output_tokens:100,stream:true,input:[]})})),/physical_request_limit/);
  assert.equal(r.sent.length,1);
  assert.equal(readTransport(folder.path).ok,false);
});

test('route change while waiting for a lease does not fall back to DNS',async t=>{
  const r=setup(t,wire(complete()));
  r.config.budget.reserve=async()=>{r.config.proxy.peer='192.0.2.2';return '1';};
  await assert.rejects(r.invoke());
  assert.equal(r.sent.length,0);
  assert.equal(r.audit().ok,false);
  assert.deepEqual(r.audit().unsettled,['1']);
});

test('empty corrupted stream can recover only with a matching settled terminal response',async t=>{
  const r=setup(t,wire(created,'{',complete()),wire(complete()));
  await r.invoke();
  assert.deepEqual([r.audit().ok,r.audit().requests,r.audit().retries,r.audit().tokens],[true,2,1,68]);
  const broken=setup(t,wire(created,'{',complete({id:'r2'})),wire(complete()));
  await assert.rejects(broken.invoke());
  assert.deepEqual([broken.audit().ok,broken.sent.length],[false,1]);
});

const functions=[{type:'function',name:'fake'}];
const callTool=r=>r.invoke('solver',undefined,functions);
const output=(item,i=0)=>({...done,item,output_index:i});
const added=(item,i=0)=>({type:'response.output_item.added',output_index:i,item:{...item,arguments:''}});
const other={...tool,id:'T2',call_id:'c2',arguments:'{"key":"value"}'};
const damaged={...tool,arguments:'{"private":"never-logged"'};
const badArgs=()=>wire(created,output(damaged),complete({output:[damaged]}));
const good=()=>wire(added(other),output(other),complete({id:'fresh',output:[other]}));

for(const [reason,bad] of [
  ['invalid_json_object',badArgs],
  ['gpt_response_id_changed',()=>wire(created,output(tool),complete({id:'changed',output:[tool]}))],
  ['delta_final_mismatch',()=>wire({type:'response.function_call_arguments.delta',item_id:'tool',delta:'{"x":3}'},
      output(tool),complete({output:[tool]}))],
  ['index_conflict',()=>wire(added(tool),added(other,1),output(other),output(tool,1),complete({output:[tool,other]}))],
  ['event_after_done',()=>wire(output(tool),output(tool),complete({output:[tool]}))],
]) test(reason+' regenerates once after billing, only second call reaches SDK',async t=>{
  const r=setup(t,bad(),good());
  const text=await (await callTool(r)).text();
  assert.equal(text.match(/event: response.output_item.done/g)?.length,1);
  assert.match(text,/fresh/);
  assert.doesNotMatch(text,/never-logged|"call_id":"call"/);
  const audit=r.audit();
  assert.deepEqual([audit.ok,audit.requests,audit.retries,audit.tokens],[true,2,1,68]);
  assert.deepEqual(r.sent[0],r.sent[1]);
  assert.deepEqual(r.charged.map(([lease])=>lease),['1','2']);
  assert.match(r.events(),new RegExp(reason));
  assert.doesNotMatch(r.events(),/never-logged/);
  const events=r.events().trim().split('\n').map(JSON.parse);
  assert.deepEqual(events.filter(e=>e.event==='release').map(e=>e.lease),['2']);
  assert.ok(events.findIndex(e=>e.event==='settlement_accepted')<events.findIndex(e=>e.lease==='2'));
});

test('retry cap, tool ambiguity, hosted side effects, cancellation and missing usage',async t=>{
  const twice=setup(t,badArgs(),badArgs(),good());
  await assert.rejects(callTool(twice),/invalid_gpt_tool_arguments/);
  assert.equal(twice.sent.length,2);
  assert.doesNotMatch(twice.events(),/"release"/);
  const custom={...tool,type:'custom_tool_call'};
  for(const bad of [wire(output(custom),complete({output:[]})),wire(output(tool),complete({output:[tool],usage:null})),
    wire(output(damaged),complete({status:'incomplete',output:[damaged]}))]){
    const r=setup(t,bad,good());
    await assert.rejects(callTool(r));
    assert.equal(r.sent.length,1);
    assert.doesNotMatch(r.events(),/"release"/);
  }
  const hosted=setup(t,badArgs(),good());
  await assert.rejects(hosted.invoke('solver',undefined,[...functions,{type:'web_search'}]));
  assert.equal(hosted.sent.length,1);
  const cancelled=setup(t,badArgs(),good()),controller=new AbortController();
  cancelled.config.budget.settle=async()=>controller.abort();
  await assert.rejects(cancelled.invoke('solver',controller.signal,functions));
  assert.equal(cancelled.sent.length,1);
});

test('ignore JSON layout only, preserve spaces inside quoted tool arguments',async t=>{
  const item={...tool,arguments:'{"msg":"a b"}'};
  const r=setup(t,wire(output({...item,arguments:'{ "msg" : "a b" }'}),complete({output:[item]})));
  await callTool(r);
  assert.equal(r.audit().retries,0);
  const changed=setup(t,wire(output({...item,arguments:'{"msg":"ab"}'}),complete({output:[item]})),good());
  await callTool(changed);
  assert.match(changed.events(),/done_final_mismatch/);
});

test('policy refusal and usage status are independent, no regeneration',async t=>{
  for(const bill of [null,usage]){
    const r=setup(t,wire({...failed,response:{...failed.response,usage:bill,error:{code:'cyber_policy'}}}),good());
    await assert.rejects(callTool(r),/gpt_policy_refusal/);
    assert.deepEqual([r.sent.length,r.audit().tokens,r.audit().unsettled.length],[1,bill?34:0,bill?0:1]);
    assert.match(r.events(),/cyber_policy/);
    assert.match(r.events(),bill?/"usage_state":"known"/:/"usage_state":"missing"/);
    assert.doesNotMatch(r.events(),/"release"|stream_retry/);
  }
});

test('audit rejects altered request or claimed delivery on a regeneration',async t=>{
  const r=setup(t,badArgs(),good());
  await callTool(r);
  const rows=r.events().trim().split('\n').map(JSON.parse);
  for(const corrupt of [
    es=>es.find(x=>x.event==='stream_retry').output_delivered=true,
    es=>es.find(x=>x.retryOf).request_hash='different',
    es=>Object.assign(es.find(x=>x.retryOf),{attempt:0,retryOf:null}),
  ]){
    const es=structuredClone(rows);corrupt(es);
    writeFileSync(join(r.directory,'provider-events.jsonl'),es.map(x=>JSON.stringify(x)).join('\n')+'\n');
    assert.throws(r.audit,/retry_receipt|duplicate_logical/);
  }
});

test('training rejects missing, repeated or inconsistent host accounting',async t=>{
  const r=setup(t,good());
  await callTool(r);
  const audit=()=>readTransport(r.directory,{requireHost:true});
  const file=join(r.directory,'host-ledger.jsonl');
  const save=rows=>writeFileSync(file,rows.map(row=>JSON.stringify({...row,peer:r.config.ingress.peer,lease:'1'})).join('\n')+'\n');
  const rows=[{event:'reserved',model},{event:'headers',status:200},
    {event:'terminal',response_id:'fresh',usage:r.charged[0][1],model},
    {event:'settled',usage:r.charged[0][1]}];
  save(rows);
  assert.equal(audit().tokens,34);
  save(rows.slice(0,-1));
  assert.throws(audit,/incomplete_host_ledger/);
  save([...rows,rows[3]]);
  assert.throws(audit,/host_ledger_mismatch/);
  save([...rows.slice(0,3),{event:'settled',usage:{...r.charged[0][1],input_tokens:16}}]);
  assert.throws(audit,/host_ledger_mismatch/);
});
