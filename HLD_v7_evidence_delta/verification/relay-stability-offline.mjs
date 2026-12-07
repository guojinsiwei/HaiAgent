import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime, {createUserMessage} from '@deepseek-ai/dsh-llm';
import {DeepSeekAdapter, resolveAdapterOptions} from '@deepseek-ai/dsh-llm-deepseek';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import {guardedFetch} from './provider-guard.mjs';

const model='deepseek-flash';
const endpoint='https://api.relaycore.cn/v1/messages';
const frame = event => 'event: '+event.type+'\ndata: '+JSON.stringify(event)+'\n\n';
const sse = (block, stop, complete=true) => [
  {type:'message_start',message:{id:'msg-offline',type:'message',role:'assistant',model,usage:{input_tokens:10,output_tokens:0}}},
  {type:'content_block_start',index:0,content_block:block},
  {type:'content_block_stop',index:0},
  ...(complete?[{type:'message_delta',delta:{stop_reason:stop},usage:{output_tokens:4}},{type:'message_stop'}]:[])
].map(frame).join('');
const tool=(id, value)=>({type:'tool_use',id,name:'record_fixture',input:{value}});
const headers = n => ({'content-type':'text/event-stream','x-request-id':'fixture-'+n,'cdn-requestid':'cdn-'+n,
  'authorization':'REDACTED_USE_ENV'});
const readEvents = (root,name) => fs.readFileSync(path.join(root,name),'utf8').trim().split('\n').map(JSON.parse);

test('native tool loop resumes twice from committed receipts with no repeated side effects', {timeout:30000}, async t => {
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'relay-offline-'));
  const ctx=new Context();
  t.after(async()=>{await ctx.fiber.dispose();fs.rmSync(root,{recursive:true});});
  for (const plugin of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry]) await ctx.plugin(plugin);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const effect=path.join(root,'effects');
  ctx.tools.register({name:'record_fixture',description:'Append one marker to the fixture journal.',
    parameters:{type:'object',properties:{value:{type:'string'}},required:['value']},
    isConcurrencySafe:()=>false,output:{schema:{type:'object'},render:r=>[{type:'text',text:r.value}]},
    async execute({value}) {
      fs.appendFileSync(effect,value+'\n',{flush:true});
      return {value};
    }});
  const sent=[], settlements=[];
  const safetyBudget={
    reserve:async()=>String(sent.length+1),
    settle:async(lease,usage)=>{settlements.push([lease,usage]);},
    halt:async()=>{}
  };
  const fakeProvider=async(url,init)=>{
    assert.equal(url,endpoint);
    sent.push(init.body);
    const n=sent.length;
    if(n===2) {
      let started=false;
      return new Response(new ReadableStream({
        pull(controller) {
          if(started) return controller.error(Object.assign(Error('offline socket cut'),{code:'UND_ERR_SOCKET'}));
          started=true;
          controller.enqueue(Buffer.from(sse(tool('discarded-cut','NEVER'), 'tool_use',false)));
        }
      }),{headers:headers(n)});
    }
    if(n===5) {
      return new Response(sse(tool('discarded-upstream','NEVER'),'tool_use',false)+
        frame({type:'error',error:{type:'upstream_stream_error'}}),{headers:headers(n)});
    }
    // Another complete tool block arrived, but the message never finished.
    if(n===6) return new Response(sse(tool('discarded-eof','NEVER'),'tool_use',false),{headers:headers(n)});
    if(n===1 || n===4) return new Response(sse(tool(n===1?'first-id':'second-id',n===1?'first':'second'),'tool_use'),{headers:headers(n)});
    if(n===3 || n===7) {
      if(n===3) return new Response(frame({type:'error',error:{type:'upstream_stream_read_error'}}),{headers:headers(n)});
      const body=sse({type:'text',text:'Done'},'end_turn');
      const boundary=body.lastIndexOf('message_stop')+'message_'.length;
      return new Response(new ReadableStream({start(controller){
        controller.enqueue(Buffer.from(body.slice(0,boundary)));
        controller.enqueue(Buffer.from(body.slice(boundary)));
        // As with an open provider keep-alive, message_stop must suffice.
      }}),{headers:headers(n)});
    }
    assert.fail('unexpected physical request '+n);
  };
  let now=Date.now();
  const old=globalThis.fetch;
  const priorEndpoint=process.env.DSH_EXPECT_ENDPOINT;
  process.env.DSH_EXPECT_ENDPOINT=endpoint;
  globalThis.fetch=guardedFetch(fakeProvider,{directory:root,budget:safetyBudget,clock:()=>now,sleep:async ms=>{now+=ms;}});
  t.after(()=>{
    globalThis.fetch=old;
    if (priorEndpoint===undefined) delete process.env.DSH_EXPECT_ENDPOINT;
    else process.env.DSH_EXPECT_ENDPOINT=priorEndpoint;
  });
  const config=resolveAdapterOptions({baseURL:'https://api.relaycore.cn',thinking:'disabled',reasoningEffort:'off',
    models:[{id:model,contextWindow:128000,maxTokens:16384,inputModalities:['text']}]});
  const adapter=new DeepSeekAdapter({options:()=>config,resolveAuth:async()=>({headers:{'x-api-key':'offline'}}),
    resolveUserId:()=> 'offline',prepareExtensions:async()=>({fields:{},accept:async()=>{}})});
  ctx.llm.registerAdapter(['offline'],adapter);
  const agent=await ctx.agentLoop.create('fixture',{provider:'offline',model},{cwd:root});
  const errors=[];
  ctx.on('agent/error',e=>errors.push(String(e.error?.cause?.stack ?? e.error?.stack ??
    e.failure?.message ?? e.message ?? 'native agent error')));
  const idle=new Promise(resolve=>{
    const remove=ctx.on('agent/status',({agent: a,status})=>{if(a===agent && status==='idle'){remove();resolve();}});
  });
  agent.followup(createUserMessage({content:[{type:'text',text:'Use the fixture tool.'}],source:{kind:'user'}}));
  await idle;
  assert.deepEqual(errors,[],JSON.stringify({sent:sent.length, errors}));
  assert.equal(fs.readFileSync(effect,'utf8'),'first\nsecond\n');
  assert.equal(sent.length,7);
  assert.equal(sent[1],sent[2]);
  assert.equal(sent[2],sent[3]);
  assert.equal(sent[4],sent[5]);
  assert.equal(sent[5],sent[6]);
  const checkpoints=readEvents(root,'relay-tool-checkpoints.jsonl');
  assert.deepEqual(checkpoints.map(c=>c.toolResults.map(r=>r.id)),[['first-id'],['second-id']]);
  const journal=readEvents(root,'provider-events.jsonl');
  assert.equal(journal.filter(e=>e.event==='checkpoint_resume').length,4);
  assert.equal(journal.filter(e=>e.event==='settlement_accepted').length,3);
  assert.deepEqual(settlements.filter(([,usage])=>!usage).map(([lease])=>lease),['2','3','5','6']);
  const logged=journal.filter(e=>e.event==='response_headers');
  assert.equal(logged.length,7);
  assert.equal(logged[5].ids['x-request-id'],'fixture-6');
  assert.equal(logged[5].ids['cdn-requestid'],'cdn-6');
  assert.ok(!JSON.stringify(journal).includes('never-log-this'));
});
