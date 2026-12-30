import assert from 'node:assert/strict';
import test from 'node:test';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {mkdtempDisposable,mkdir,readdir,readFile} from 'node:fs/promises';
import {Context} from '@deepseek-ai/cordis';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import LlmRuntime,{createUserMessage,LlmAdapter} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import * as plugin from '../../../Delta_v4D_Lite/src/plugin.mjs';
import {independentReadHint} from './independent-reads.mjs';

// Real DSH and plugin hooks. The scripted model only emits predeclared tool calls.
// Inputs stay in memory, only the plugin's private audit fixture touches this directory.
async function emulate(groupSize,parallel,deny=false) {
 const area=await mkdtempDisposable(fileURLToPath(new URL('./.trial-', import.meta.url)));
 const ctx=new Context();
 try {
  const workspace=path.join(area.path,'work'),auditDir=path.join(area.path,'audit');
  await mkdir(workspace);
  for(const service of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(service);
  await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
  const executed=[],admitted=[],requests=[];
  let active=0,peak=0;
  ctx.tools.register({name:'read',description:'Read one test fixture with no side effects.',
   parameters:{type:'object',additionalProperties:true},isConcurrencySafe:()=>parallel,
   output:{schema:{type:'object',additionalProperties:true},render:(_args,r)=>[{type:'text',text:r.value}]},
   async execute({file_path}) {
    assert.ok(['A','B','C'].includes(file_path));executed.push(file_path);
    peak=Math.max(peak,++active);await new Promise(resolve=>setTimeout(resolve,file_path==='A'?35:5));active--;
    return {value:'observed-'+file_path};
   }});
  ctx.on('tools/pre-execute',async(e,next)=>{
   if(e.name!=='read')return next();
   admitted.push(e.callId);
   if(deny&&e.callId==='call-B')return {kind:'deny',reason:'fixture-denied'};
   return next();
  });
  await ctx.plugin(plugin,{workspace,auditDir,full:true,enabled:true,criticEnabled:false,
    monitorEnabled:false,semanticPlannerEnabled:false,explorationEnabled:false,maxAdvisorCalls:0,maxRequests:8});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:3});
  class Fixture extends LlmAdapter {
   async resolveModel(provider,id){return {provider,id,name:id};}
   async *stream(options){
    const at=requests.length*groupSize;
    requests.push(options.messages);
    assert.ok(at<=3,'unexpected model turn');
    const files=['A','B','C'].slice(at,at+groupSize);
    const blocks=files.length?files.map(f=>({type:'tool-call',id:'call-'+f,name:'read',arguments:JSON.stringify({file_path:f,limit:10})})):
       [{type:'text',text:'Inspection complete.'}];
    for(const [index,block] of blocks.entries()){
     yield{type:'block-start',index,blockType:block.type};
     if(files.length)yield{type:'tool-call-delta',index,id:block.id,name:block.name,argumentsDelta:block.arguments};
     else yield{type:'text-delta',index,text:block.text};
     yield{type:'block-end',index,block};
    }
    yield{type:'usage',usage:{inputTokens:0,outputTokens:0}};
    yield{type:'finish',reason:{kind:files.length?'tool-calls':'stop'}};
   }
  }
  ctx.llm.registerAdapter(['fixture'],new Fixture());
  const agent=await ctx.agentLoop.create('dispatch-fixture',{provider:'fixture',model:'fixture'},{cwd:workspace});
  const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
  agent.followup(createUserMessage({source:{kind:'user'},content:[{type:'text',text:'Inspect fixtures A, B and C.'}]}));
  await idle;
  assert.deepEqual(admitted.sort(),['call-A','call-B','call-C']);
  assert.deepEqual(executed.sort(),deny?['A','C']:['A','B','C']);
  const receipts=requests.at(-1).filter(m=>m.role==='tool');
  assert.deepEqual(receipts.map(m=>m.toolCallId),['call-A','call-B','call-C']);
  const files=(await readdir(auditDir,{recursive:true})).filter(p=>/[\\/]E[0-9]+\.json$/u.test(p));
  const saved=await Promise.all(files.map(async f=>JSON.parse(await readFile(path.join(auditDir,f),'utf8'))));
  assert.deepEqual(saved.map(r=>r.evidence.callId).sort(),executed.map(f=>'call-'+f));
  for(const row of saved)assert.ok(JSON.stringify(row.native).includes('observed-'+row.evidence.callId.at(-1)));
  assert.equal(requests.length,groupSize===1?4:2);
  console.log({groupSize,parallel,deny,peak,solver:requests.length,executed:executed.length,raw:saved.length});
  return peak;
 }finally{await ctx.fiber.dispose();await area.remove();}
}
test('native reads keep distinct calls and receipts through real DSH and the Lite execution hooks',{timeout:25000},async()=>{
 assert.ok(independentReadHint(true));assert.equal(independentReadHint(false),'');
 assert.equal(await emulate(1,true),1);
 assert.equal(await emulate(3,false),1);
 assert.ok(await emulate(3,true)>1);
 await emulate(3,true,true);
});
