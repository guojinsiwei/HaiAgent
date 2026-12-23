import test from 'node:test';
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {mkdtempDisposable,mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import {registerHooks} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {Context} from '@deepseek-ai/cordis';
import {agentEvents} from '@deepseek-ai/dsh-agent';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import {createScope} from '@deepseek-ai/dsh-scope';
import {Session} from '@deepseek-ai/dsh-session';
import {endpoint,model,readTransport} from '../infra/responses.mjs';
import {collect} from '../evolution/receipts.mjs';
import {workerId} from '../evolution/protocol.mjs';
import {digest} from '../src/policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

// Tests use the existing sibling DSH install, including its exact pi-ai build.
const parentURL=import.meta.resolve('@deepseek-ai/dsh-llm-pi-ai');
const hook=registerHooks({resolve(name,context,next){
  return next(name,name.startsWith('@earendil-works/')?{...context,parentURL}:context);
}});
const {installSolver,headlessTools}=await import('./solver.mjs');
const {settleLocal}=await import('../deployment/worker.mjs');
hook.deregister();

const headless={DSH_APPROVAL_POLICY:'never',DSH_PERMISSION_MODE:'danger-full-access'};
const bash={name:'bash',description:'Local shell',parameters:{type:'object',required:['command'],properties:{
  command:{type:'string'},sandbox_permissions:{type:'string'},justification:{type:'string'}}}};
test('only remove unavailable optional fields from the headless model-facing schema',()=>{
  const context={tools:['bash','edit','write','other'].map(name=>({...bash,name}))};
  assert.equal(headlessTools(context,{}),context);
  assert.equal(headlessTools(context,{...headless,DSH_PERMISSION_MODE:'workspace-write'}),context);
  const visible=headlessTools(context,headless);
  for(const t of visible.tools.slice(0,3))assert.deepEqual(Object.keys(t.parameters.properties),['command']);
  assert.equal(visible.tools[3],context.tools[3]);
  assert.ok(bash.parameters.properties.justification);
  const required={...bash,parameters:{...bash.parameters,required:['command','justification']}};
  assert.equal(headlessTools({tools:[required]},headless).tools[0],required);
});

test('an ACK lost after local billing resends only the same acknowledgement',async()=>{
  const calls=[];
  const send=async(path,body)=>{
    calls.push([path,body]);
    if(calls.length===1)throw Error('socket reset');
    return new Response();
  };
  await settleLocal(send,'lease',{input_tokens:4});
  assert.equal(calls.length,2);
  assert.deepEqual(calls[0],calls[1]);
  assert.equal(calls[0][0],'/settle');
  let n=0;
  await assert.rejects(settleLocal(async()=>{n++;return new Response(null,{status:409});},'lease',{}),/rejected/);
  assert.equal(n,1);
  await assert.rejects(settleLocal(send,'lease',null),/unavailable/);
  assert.equal(calls.length,2);
});

function toolReply(broken) {
  const args=broken?'{"value":"discarded"':'{"value":"verified"}';
  const item={type:'function_call',name:'record',id:'item',call_id:'call',arguments:args};
  const response={id:broken?'first':'second',model};
  const events=[
    {type:'response.created',response},
    {type:'response.output_item.added',output_index:0,item:{...item,arguments:''}},
    {type:'response.function_call_arguments.delta',output_index:0,item_id:item.id,delta:args},
    {type:'response.output_item.done',output_index:0,item},
    {type:'response.completed',response:{...response,status:'completed',output:[item],
      usage:{input_tokens:12,output_tokens:3,total_tokens:15}}}
  ];
  return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),
    {headers:{'content-type':'text/event-stream'}});
}

function reply() {
  const response={model,id:'resp_'+randomUUID(),status:'completed',
    usage:{input_tokens:21,output_tokens:1,total_tokens:22}};
  const part={type:'output_text',text:'ok',annotations:[]};
  const item={type:'message',role:'assistant',status:'completed',id:'msg_1',content:[part]};
  const events=[
    {type:'response.created',response:{id:response.id,model}},
    {type:'response.output_item.added',output_index:0,item:{...item,content:[],status:'in_progress'}},
    {type:'response.content_part.added',output_index:0,content_index:0,part:{...part,text:''}},
    {type:'response.output_text.delta',output_index:0,content_index:0,delta:'ok'},
    {type:'response.output_item.done',output_index:0,item},
    {type:'response.completed',response:{...response,output:[item]}}
  ];
  return new Response(events.map(e=>'data: '+JSON.stringify(e)+'\n\n').join(''),
    {headers:{'content-type':'text/event-stream'}});
}

// Advance the real DSH, SDK and transport timers without spending wall time.
// No completed role output is visible while the response is being charged.
async function delayedReply(t,elapsed) {
  const response=reply(), body=Buffer.from(await response.text());
  let sent=0;
  return new Response(new ReadableStream({
    pull(c) {
      const step=Math.min(60000,elapsed-sent);
      t.mock.timers.tick(step);
      sent+=step;
      if(sent<elapsed)c.enqueue(Buffer.from(': receiving\n\n'));
      else {c.enqueue(body);c.close();}
    }
  },{highWaterMark:0}),{headers:response.headers});
}

for (const benchmark of ['swegym','appworld']) test(benchmark+' DSH worker with an in-memory provider', async t=>{
  await using tmp=await mkdtempDisposable(fileURLToPath(new URL('worker-',import.meta.url)));
  const workspace=path.join(tmp.path,'task'),directory=path.join(tmp.path,'attempt');
  await mkdir(workspace); await mkdir(directory);
  const taskInstructionPath='TASK.md',evoPolicy=path.join(tmp.path,'policy.json');
  await writeFile(path.join(workspace,taskInstructionPath),'Offline host integration check.');
  const task=benchmark+':example',experiment=digest('offline');
  const policy={version:1,rules:benchmark==='swegym'?{}:{initial:'branch'}};
  const policyId=digest(policy),arm=benchmark==='swegym'?'parent':policyId;
  const job={id:digest([experiment,task,arm]),experiment,task,benchmark,arm,policy,policyId,workerId,
    source:workflowSourceIdentity().sourceHash};
  await writeFile(evoPolicy,JSON.stringify(policy));
  const env={...headless,HLD_PLANNER_PROTOCOL:'3',DELTA2_VALIDATION_ID:experiment,DELTA2_TASK_ID:task,
    KZ_APPWORLD:benchmark==='appworld'?'1':'0'};
  for (const [k,v] of Object.entries(env)) {
    const old=process.env[k];
    t.after(()=>{if (old===undefined) delete process.env[k]; else process.env[k]=old;});
    process.env[k]=v;
  }
  t.mock.method(globalThis,'fetch',async()=>{throw Error('Unexpected network fallback');});
  const key='fixture-'+randomUUID(),peer='192.0.2.1';
  const ingress={peer,endpoint,fallback:false,host:new URL(endpoint).hostname,utc:new Date().toISOString(),
    tls:'TLSv1.3',http_head:404,origins:['https://ipinfo.io/'+peer+'/json','https://ipwho.is/'+peer]
      .map(source=>({source,country:'CN',city:'Guangzhou'}))};
  const calls=[],settled=[];
  const proxy={peer,endpoint,fallback:false,post:async({body,headers})=>{
    assert.equal(headers.get('authorization'),'Bearer '+key);
    calls.push(JSON.parse(body));
    if(calls.length>2)return toolReply(calls.length===3);
    if(benchmark==='appworld')return delayedReply(t,calls.length===1?650000:367000);
    return reply();
  }};
  const budget={reserve:async()=>randomUUID(),settle:async(lease,u)=>settled.push(u)};
  const options={job,workspace,directory,taskInstructionPath,evoPolicy,key,budget,ingress,proxy};
  const ctx=new Context();
  try {
    await ctx.plugin(LlmRuntime);
    await ctx.plugin(SystemPrompt,{});
    await ctx.plugin(ToolRuntime,{mode:'native'});
    await assert.rejects(installSolver(ctx,{...options,job:{...job,policy:{}}}),/policy mismatch/);
    const route=await installSolver(ctx,options);
    const session=Session.create('delta2-evo');
    const agent={id:session.id,session,status:'running'};
    agent.ctx=createScope(ctx,agent).ctx;
    const signal=new AbortController().signal;
    await agentEvents(ctx,agent).waterfall('agent/pre-step',
      {agent,turn:1,step:1,signal,messages:[]},async()=>({kind:'enter',messages:[]}));
    const logs=path.join(directory,'kz');
    const journal=(await readdir(logs)).find(n=>n.endsWith('.jsonl'));
    const {reviewTimingPin:pin}=JSON.parse(await readFile(path.join(logs,journal.slice(0,-1)),'utf8'));
    assert.equal(pin.explorationId,policyId);
    assert.equal(pin.taskId,task);
    assert.equal(pin.monitorEnabled,false);
    assert.equal(pin.plannerProtocol,3);
    if(benchmark==='appworld')t.mock.timers.enable({apis:['setTimeout']});
    for (const sessionId of [session.id,session.id+':kz:semantic_planner:1']) {
      const chunks=await Array.fromAsync(ctx.llm.stream({...route,sessionId,signal,system:'offline',
        tools:[],messages:[{role:'user',content:[{type:'text',text:'ok'}]}]}));
      assert.equal(chunks.at(-1).reason?.kind,'stop',JSON.stringify(chunks.at(-1)));
    }
    assert.equal(calls.length,2);
    assert.ok(calls.every(c=>c.reasoning.effort==='low' && c.model===model && c.store===false));
    assert.equal(settled.length,2);
    const audit=readTransport(directory);
    assert.equal(audit.ok,true);
    assert.equal(audit.tokens,44);
    assert.deepEqual({...audit.roles},{solver:{requests:1,tokens:22},semantic_planner:{requests:1,tokens:22}});
    const chunks=await Array.fromAsync(ctx.llm.stream({...route,sessionId:session.id,signal,system:'offline',
      tools:[bash,{name:'record',description:'Offline test',parameters:{type:'object',properties:{value:{type:'string'}}}}],
      messages:[{role:'user',content:[{type:'text',text:'record'}]}]}));
    const outputs=chunks.filter(c=>c.block?.type==='tool-call').map(c=>c.block);
    assert.equal(outputs.length,1,JSON.stringify(chunks));
    assert.equal(outputs[0].name,'record');
    assert.deepEqual(JSON.parse(outputs[0].arguments),{value:'verified'});
    assert.ok(!JSON.stringify(chunks).includes('discarded'));
    assert.equal(settled.length,4);
    assert.equal(calls.length,4);
    assert.deepEqual(calls[2],calls[3]);
    assert.deepEqual(Object.keys(calls[2].tools.find(t=>t.name==='bash').parameters.properties),['command']);
    assert.equal(globalThis.fetch.mock.callCount(),0);
    assert.ok(!(await readFile(path.join(directory,'provider-events.jsonl'),'utf8')).includes(key));
    // Official/environment fixtures exist only inside this disposable test.
    await writeFile(path.join(directory,'official.json'),JSON.stringify({id:task,score:0}));
    await writeFile(path.join(directory,'run.json'),JSON.stringify({
      id:job.id,environment:digest('fixture'),engineeringClean:true
    }));
    const row=collect(directory,job);
    assert.equal(row.baseConfig,pin.baseConfigId);
    assert.equal(row.score,0);
    assert.equal(row.tokens,74);
    assert.equal(row.retries,1);
  } finally {await ctx.fiber.dispose();}
});
