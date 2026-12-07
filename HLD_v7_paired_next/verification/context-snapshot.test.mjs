import assert from 'node:assert/strict';
import test from 'node:test';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {mkdtemp,mkdir,readFile,readdir,realpath,rm} from 'node:fs/promises';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime,{LlmAdapter,createUserMessage} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import SystemPrompt,{joinContextSections} from '@deepseek-ai/dsh-system-prompt';
import * as candidate from '../src/plugin.mjs';

test('only rewrite an exact, named large snapshot, keeping source metadata and the host-owned sections',()=>{
  const before='x'.repeat(8192),after='{{literal}}\n$&';
  const sections=[{name:'other',text:'host instruction'},{name:'kz:evidence',text:before}];
  const m=createUserMessage({content:[{type:'text',text:joinContextSections(sections)}],source:{kind:'runtime-context',form:'snapshot',sections}});
  const next=candidate.updatePendingSnapshot(m,before,after);
  assert.equal(next.id,m.id);
  assert.deepEqual(next.source.sections,[sections[0],{name:'kz:evidence',text:after}]);
  assert.equal(next.content[0].text,joinContextSections(next.source.sections));
  assert.equal(m.source.sections[1].text,before);
  for(const bad of [undefined,{...m,source:{kind:'user'}},{...m,source:{...m.source,sections:[...sections,sections[1]]}},
    {...m,content:[{type:'text',text:'late host instruction'}]}]) assert.equal(candidate.updatePendingSnapshot(bad,before,after),null);
  assert.equal(candidate.updatePendingSnapshot(m,before+'changed',after),null);
  assert.equal(candidate.updatePendingSnapshot(m,'short',after),null);
});

test('native DSH commits the fresh evidence and other host context together on a long tool sequence',async t=>{
  const base=await realpath(await mkdtemp(path.join(tmpdir(),'hld-snapshot-'))),work=path.join(base,'work'),audit=path.join(base,'audit');
  await mkdir(work);
  const ctx=new Context();
  t.after(async()=>{await ctx.fiber.dispose();await rm(base,{recursive:true,force:true});});
  for(const plug of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(plug);
  await ctx.plugin(SystemPrompt,{});
  ctx.systemPrompt.context({name:'test:instruction',text:'Keep this host context.',order:10});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  let executed=0;
  ctx.tools.register({name:'bash',description:'Fixed offline native response',
    parameters:{type:'object',properties:{command:{type:'string'},description:{type:'string'}}},
    output:{schema:{type:'object',additionalProperties:true},render:()=>[{type:'text',text:'Read sample.'}]},
    execute(){executed++;return {kind:'foreground',exitCode:0,timedOut:false,aborted:false,signal:null,timeoutMs:1000,
      stdout:{text:'sample '+executed+' '+String(executed).repeat(2000),truncated:false},stderr:{text:'',truncated:false}};}});
  await ctx.plugin(candidate,{workspace:work,auditDir:audit,full:true,criticEnabled:false,monitorEnabled:false,
    explorationEnabled:false,semanticPlannerEnabled:false,maxRequests:15});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  let calls=0;
  const requests=[];
  class Offline extends LlmAdapter {
    async resolveModel(provider,model){return {provider,id:model,name:model};}
    async *stream(options){
      const i=++calls;
      requests.push(options.messages.flatMap(m=>m.content.filter(b=>b.type==='text').map(b=>b.text)));
      const block=i<=8?{type:'tool-call',id:'probe-'+i,name:'bash',arguments:JSON.stringify({command:'cat sample'+i,description:'Read another input'})}
        :{type:'text',text:'Collected the inputs.'};
      yield {type:'block-start',index:0,blockType:block.type};
      if(block.type==='tool-call')yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
      else yield {type:'text-delta',index:0,text:block.text};
      yield {type:'block-end',index:0,block};
      yield {type:'usage',usage:{inputTokens:1,outputTokens:1}};
      yield {type:'finish',reason:{kind:i<=8?'tool-calls':'stop'}};
    }
  }
  ctx.llm.registerAdapter(['offline'],new Offline());
  const agent=await ctx.agentLoop.create('snapshot',{provider:'offline',model:'fixture'},{cwd:work});
  const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
  agent.followup(createUserMessage({content:[{type:'text',text:'Inspect the eight samples.'}],source:{kind:'user'}}));
  await idle;
  assert.equal(executed,8);
  const events=(await readFile(path.join(audit,(await readdir(audit)).find(f=>f.endsWith('.jsonl'))),'utf8')).trim().split('\n').map(JSON.parse);
  const merges=events.filter(e=>e.event==='pre_step_context_update'&&e.in_pending_snapshot);
  assert.ok(merges.length>0,JSON.stringify(events.filter(e=>e.event==='outcome').map(e=>[e.evidence?.id,e.evidence?.stdout.length,e.evidence?.command,e.evidence?.nativeToolError])));
  for(const event of merges){
    const saved=agent.session.snapshotEvents().find(e=>e.type==='user/message' && e.data.id===event.messageId).data;
    assert.equal(saved.source.kind,'runtime-context');
    assert.equal(saved.content[0].text,joinContextSections(saved.source.sections));
    assert.equal(saved.source.sections.find(s=>s.name==='test:instruction').text,'Keep this host context.');
    const panel=JSON.parse(saved.source.sections.find(s=>s.name==='kz:evidence').text);
    assert.ok(panel.evidence.length);
    const latest=events.filter(e=>e.event==='outcome'&&e.commitSeq<event.commitSeq&&e.evidence).at(-1);
    assert.equal(panel.evidence.at(-1).id,latest.evidence.id);
    assert.ok(requests.some(texts=>texts.includes(saved.content[0].text)));
  }
});
