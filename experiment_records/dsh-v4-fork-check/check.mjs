// Offline DSH wiring check. The adapter emits two fixed, read-only tool calls.
import assert from 'node:assert/strict';
import {readFileSync,readdirSync,mkdtempSync,mkdirSync,realpathSync,writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {fileURLToPath} from 'node:url';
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
import {sha,variants,condition,temperature} from './conditions.mjs';

const at = p=>new URL(p,import.meta.url);
const json = p=>JSON.parse(readFileSync(at(p)));
const {plan} = json('../ead-five25-sol-20261220/receipts/campaign.json');
const design = json('../motivation-classics-20261220/single-1214-receipts/design.json');
const tasks = json('../motivation-classics-20261220/data/tasks.json');
assert.equal(design.id,'43fca202ef3769dc0599df53f458eeeaaf10c007e468dc52b3eb8d247b6780be');
assert.equal(design.samples,1);
const inputs = JSON.parse(gunzipSync(Buffer.from(readFileSync(at('inputs.gz.b64'),'ascii'),'base64')));
const src = at('../../Delta_v4/src/');
const hashes = Object.fromEntries(readdirSync(src).filter(x=>x.endsWith('.mjs')).sort()
  .map(x=>[x,sha(readFileSync(new URL(x,src)))]));
assert.equal(Object.keys(hashes).length,45);
assert.equal(sha(JSON.stringify(hashes)),plan.v4);
assert.equal(plan.v4,'d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea');
for(const lib of ['agent-loop','llm','tool-bash','system-prompt','session']) {
  assert.equal(json('../../HLD_cli/node_modules/@deepseek-ai/dsh-'+lib+'/package.json').version,plan.dsh);
}
process.env.HLD_PLANNER_PROTOCOL='3';
const v4=await import('../../Delta_v4/src/plugin.mjs');
const root=fileURLToPath(at('.work/'));
mkdirSync(root,{recursive:true});
const base=realpathSync(mkdtempSync(path.join(root,'offline-')));
class Shell extends LocalBash {
  async execute(spec) {
    const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
    return this.executeArgv(spec,[bash,'-c',spec.command]);
  }
}
async function check(point,arm,work) {
  const goal=tasks.find(t=>t.task===point.task).goal;
  const {prefix,memory}=inputs[point.id],lock=design.memory[point.task];
  const {plugin,transcript}=condition(point,goal,prefix,arm,lock,arm==='rb'?memory:undefined);
  const auditDir=path.join(base,point.id+'-'+arm);
  const ctx=new Context(),requests=[],executed=[];
  try {
    for(const p of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(p);
    await ctx.plugin(SystemPrompt,{});
    await ctx.plugin(ToolRuntime,{mode:'native'});
    await ctx.plugin(LocalSubprocess);
    await ctx.plugin(Shell,{cwd:work,timeoutMs:5000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(base,'dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
    await ctx.plugin(plugin);
    if(arm==='delta_v4')await ctx.plugin(v4,{...plan.profile,workspace:work,auditDir,
      costPolicy:{...plan.profile.costPolicy,provider:'offline',model:'scripted'},
      trainingPolicy:{workflow:null},enabled:true,full:true,monitorEnabled:true,criticEnabled:true,
      semanticPlannerEnabled:true,explorationEnabled:true,backtracking:false,localCorrection:true,
      reconnaissanceEnabled:true,semanticReconnaissanceSteps:3,semanticRouteWindow:12,
      semanticPlannerCooldown:4,semanticMaxRoutes:12,explorationMaxExecutions:8,
      explorationRejectLimit:2,explorationCooldownSteps:4,fullContextChars:24000,
      memoryReserveChars:8000,monitorCooldown:8,repeatedFailureThreshold:3,
      diagnosticAdvisorThreshold:14,maxAdvisorCalls:6,advisorCooldownTools:5});
    ctx.on('agent/pre-step',async(_,next)=>requests.length>=2?{kind:'reject'}:next());
    ctx.on('tools/execute',async(arg,next)=>{
      const r=await next();
      executed.push({name:arg.name??arg.toolName??arg.tool?.name,ok:!r.isError,exit:r.value?.exitCode});
      return r;
    });
    await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
    ctx.on('agent/error',e=>console.error(arm,e.error?.message??e.message??Object.keys(e)));
    class Fixed extends LlmAdapter {
      async resolveModel(provider,model){return {provider,id:model,name:model};}
      async *stream(opt) {
        const index=requests.length;
        assert(index<2&&!opt.sessionId.includes(':kz:'));
        const command=['pwd','ls'][index];
        requests.push({system:opt.system,messages:opt.messages,tools:Array.from(opt.tools??[],t=>t.name)});
        const block={type:'tool-call',id:'probe-'+index,name:'bash',
          arguments:JSON.stringify({command,description:'Check offline harness wiring.'})};
        yield {type:'block-start',index:0,blockType:block.type};
        yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
        yield {type:'block-end',index:0,block};
        yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};
        yield {type:'finish',reason:{kind:'tool-calls'}};
      }
    }
    ctx.llm.registerAdapter(['offline'],new Fixed());
    const agent=await ctx.agentLoop.create('offline-'+point.id+'-'+arm,
      {provider:'offline',model:'scripted',maxTokens:plan.profile.costPolicy.maxOutputTokens},{cwd:work});
    const idle=new Promise(resolve=>{
      const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});
    });
    agent.followup(createUserMessage({content:[{type:'text',text:goal}],source:{kind:'user'}}));
    await idle;
    assert.equal(requests.length,2);
    assert.deepEqual(executed,[{name:'bash',ok:true,exit:0},{name:'bash',ok:true,exit:0}]);
    assert.equal(requests[0].messages.filter(m=>m.role==='tool').length,0);
    const feedback=requests[1].messages.filter(m=>m.role==='tool');
    assert.equal(feedback.length,1);
    assert(JSON.stringify(feedback).includes(point.id),'pwd result missing from the second request');
    for(const r of requests) {
      const texts=r.messages.flatMap(m=>m.content.map(x=>x.text));
      assert(texts.includes(goal));
      assert.equal(texts.filter(x=>x===transcript).length,1);
      const withMemory=r.messages.filter(m=>m.content.some(x=>x.text?.includes(memory)));
      assert.deepEqual(withMemory.map(m=>m.role),arm==='rb'?['system']:[]);
      assert.equal((r.system??'').includes(memory),false);
      assert.equal(r.tools.includes('kz_strategy'),arm==='delta_v4');
      assert(r.tools.includes('bash'));
    }
    assert.deepEqual(readdirSync(work),[]);
    const temp=temperature(arm,'solver');
    assert.equal(temp,design.temperature[arm==='delta_v4'?'delta':arm]);
    assert.equal(temperature(arm,'compaction'),0.3);
    return {arm,plannedTemperature:temp,observations:sha(transcript),memory:arm==='rb'?sha(memory):null,
      requests:requests.length,nativeTools:executed.length};
  }finally{await ctx.fiber.dispose();}
}
const checks=[];
for(const point of design.points) {
  const work=path.join(base,point.id);
  mkdirSync(work);
  const runs=[];
  for(const arm of variants)runs.push(await check(point,arm,work));
  assert.equal(new Set(runs.map(r=>r.observations)).size,1);
  checks.push({task:point.task,id:point.id,priorTools:point.tools,runs});
  console.log(point.task, 'OK', point.tools, 'archived observations');
}
assert.equal(checks.length,5);
writeFileSync(at('offline.json'),JSON.stringify({at:new Date().toISOString(),dsh:plan.dsh,
  v4:plan.v4,sourcePlan:design.id,offline:true,apiCalls:0,workspace:'empty test directory',
  model:'scripted',scope:'DSH tool wiring with frozen observations. No task execution, native checkpoint restore or grading.',checks},null,2)+'\n');
