import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,mkdir,writeFile,readFile,readdir} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime,{LlmAdapter,createUserMessage} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import * as revision from '../src/plugin.mjs';

test('real DSH sends one actionable notice for a broken Critic, then honors unchanged voluntary submission as unverified', {timeout:30000}, async t=>{
  const base=await mkdtemp(path.join(tmpdir(),'hld-submit-'));
  const workspace=path.join(base,'work'),auditDir=path.join(base,'audit');
  await mkdir(workspace);
  await writeFile(path.join(workspace,'result.txt'),'42\n');
  const ctx=new Context();
  t.after(()=>ctx.fiber.dispose());
  for(const plug of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry]) await ctx.plugin(plug);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  await ctx.plugin(revision,{workspace,auditDir,full:true,monitorEnabled:false,criticEnabled:true,
    semanticPlannerEnabled:false,explorationEnabled:false});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const calls=[];
  class Script extends LlmAdapter {
    async resolveModel(provider,model){return {provider,id:model,name:model};}
    async *stream(options){
      const critic=options.sessionId.includes(':kz:critic:');
      calls.push(critic?'critic':'solver');
      assert.ok(calls.length<=4);
      const text=critic?'{"truncated":':'The saved answer is 42.';
      yield {type:'block-start',index:0,blockType:'text'};
      yield {type:'text-delta',index:0,text};
      yield {type:'block-end',index:0,block:{type:'text',text}};
      yield {type:'usage',usage:{inputTokens:10,outputTokens:4}};
      yield {type:'finish',reason:{kind:'stop'}};
    }
  }
  ctx.llm.registerAdapter(['submission-test'],new Script());
  const agent=await ctx.agentLoop.create('submission-review',{provider:'submission-test',model:'offline'},{cwd:workspace});
  const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
  agent.followup(createUserMessage({content:[{type:'text',text:'Save 42 in result.txt.'}],source:{kind:'user'}}));
  await idle;
  const file=(await readdir(auditDir)).find(f=>f.endsWith('.jsonl'));
  const events=(await readFile(path.join(auditDir,file),'utf8')).trim().split('\n').map(JSON.parse);
  assert.deepEqual(calls,['solver','critic','solver']);
  assert.equal(events.filter(e=>e.event==='completion_advisory'&&e.steered).length,1);
  assert.equal(events.filter(e=>e.event==='completion_advisory_unchanged').length,1);
  assert.equal(events.filter(e=>e.event==='critic_review'&&e.accepted).length,0);
});
