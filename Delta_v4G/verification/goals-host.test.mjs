import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,mkdir,writeFile,readdir,readFile} from 'node:fs/promises';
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
import LocalSubprocess from '@deepseek-ai/dsh-subprocess-local';
import LocalBash from '@deepseek-ai/dsh-bash-local';
import * as ShellEnv from '@deepseek-ai/dsh-shell-env';
import * as BashTool from '@deepseek-ai/dsh-tool-bash';
import * as plugin from '../src/plugin.mjs';

class Shell extends LocalBash {
  async execute(spec){
    const bin=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
    return this.executeArgv(spec,[bin,'-c',spec.command]);
  }
}

test('Native DSH updates a goal using a solver receipt, leaving the original v4 public verdict intact',{timeout:20000},async()=>{
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'v4g-host-'));
  const work=path.join(dir.path,'work'),auditDir=path.join(dir.path,'audit');
  await mkdir(work);
  await writeFile(path.join(work,'answer.js'),'module.exports=(condition,x,y)=>x;');
  await writeFile(path.join(work,'check.cjs'),"console.log('source='+require('./answer.js')('c','x','y'));");
  const ctx=new Context();
  let n=0;
  try{
    for(const p of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(p);
    await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
    await ctx.plugin(LocalSubprocess);await ctx.plugin(Shell,{cwd:work,timeoutMs:5000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(dir.path,'dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
    await ctx.plugin(plugin,{workspace:work,auditDir,full:true,criticEnabled:true,monitorEnabled:false,
      explorationEnabled:false,semanticPlannerEnabled:false,maxRequests:10});
    await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
    class Model extends LlmAdapter{
      async resolveModel(provider,model){return {provider,id:model,name:model};}
      async *stream(opt){
        let block;
        if(opt.sessionId.includes(':kz:critic:')){
          const msg=JSON.parse(opt.messages[0].content[0].text);
          assert.equal(msg.contrast_required,undefined);
          assert.equal(msg.contrast,undefined);
          const r=msg.actual_check_observations?.[0];
          const reply=r?{decision:'accept',checks:[],gaps:[],requirement_refs:['Q1'],
            requirement_evidence:[{requirement_ref:'Q1',evidence_ids:[r.evidence_id],reason:'Direct observation of the specified source.'}]}:
          {decision:'revise',requirements:[],gaps:[],checks:[{arguments:{command:'node check.cjs',description:'Compare distinct sources.'},
            requirement_refs:['Q1'],stdout_contains:['source=x'],gap_ids:[],
            provenance:{kind:'public_spec',author:'task',expected_rule:'source=x',sources:[{kind:'task',requirement_ref:'Q1'}],
              independence:'The required result is explicitly stated.'}}]};
          block={type:'text',text:JSON.stringify(reply)};
        }else if(n++===0){
          block={type:'tool-call',name:'kz_update',id:'goals',arguments:JSON.stringify({subgoal_plan:[{
            id:'G1',title:'Preserve source',acceptance:'Prefer x to condition',targets:['answer.js'],depends_on:[],
            }]})};
        }else if(n===2){
          block={type:'tool-call',name:'bash',id:'native-check',arguments:JSON.stringify({command:'node check.cjs',description:'Compare distinct sources.'})};
        }else if(n===3){
          block={type:'tool-call',name:'kz_update',id:'attach',arguments:JSON.stringify({goal_bindings:[
            {subgoal_id:'G1',revision:1,evidence_id:'E1',reason:'Direct invocation showed the expected source.',stdout_contains:['source=x']}
          ]})};
        }else block={type:'text',text:'Ready to submit.'};
        yield {type:'block-start',index:0,blockType:block.type};
        if(block.type==='text')yield {type:'text-delta',index:0,text:block.text};
        else yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
        yield {type:'block-end',index:0,block};
        yield {type:'usage',usage:{inputTokens:10,outputTokens:4}};
        yield {type:'finish',reason:{kind:block.type==='text'?'stop':'tool-calls'}};
      }
    }
    ctx.llm.registerAdapter(['offline-test'],new Model());
    const agent=await ctx.agentLoop.create('v4g-test',{provider:'offline-test',model:'offline'},{cwd:work});
    const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
    agent.followup(createUserMessage({content:[{type:'text',text:'# Requirements\n- Return source=x for distinct labels.'}],source:{kind:'user'}}));
    await idle;
    const names=await readdir(auditDir);
    const data=async suffix=>readFile(path.join(auditDir,names.find(f=>f.endsWith(suffix))),'utf8');
    const rows=(await data('.jsonl')).trim().split('\n').map(s=>JSON.parse(s));
    const s=JSON.parse(await data('.json')).full;
    const binding=rows.find(x=>x.event==='goal_observation_binding');
    assert.equal(binding?.passed,true,JSON.stringify(binding));
    assert.equal(s.subgoals.items.G1.status,'check_passed');
    assert.equal(s.subgoals.items.G1.proof.evidence,'E1');
    assert.equal(rows.find(x=>x.event==='critic_review')?.accepted,true);
    assert.equal(rows.some(x=>x.event==='critic_contrast'),false);
  }finally{await ctx.fiber.dispose();}
});
