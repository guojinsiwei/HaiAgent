import assert from 'node:assert/strict';
import fs from 'node:fs';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';
import {pathToFileURL} from 'node:url';
import {installFull} from '../../src/full-integration.mjs';
import {FullTask} from '../../src/full-task.mjs';
import {Policy} from '../../src/policy.mjs';

// Actual Cordis/DSH dispatch, scripted local adapter, no network or task commands.
const require=createRequire(new URL('../../package.json',import.meta.url));
const get=name=>import(pathToFileURL(require.resolve(name)));
const {Context}=await get('@deepseek-ai/cordis');
const {default:LlmRuntime,LlmAdapter}=await get('@deepseek-ai/dsh-llm');
const {default:ToolRuntime}=await get('@deepseek-ai/dsh-tools');
const {default:SystemPrompt}=await get('@deepseek-ai/dsh-system-prompt');
const ctx=new Context(),seen=[],events=[];
await ctx.plugin(LlmRuntime);await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
const entry={id:'native-compaction-zero-network',full:new FullTask({}),policy:new Policy()};
class Adapter extends LlmAdapter {
  async resolveModel(provider,model){return {provider,id:model,name:model};}
  async *stream(options){
    seen.push({maxTokens:options.maxTokens,hasInstruction:options.messages.at(-1).content.at(-1).text.includes('1000 words')});
    yield {type:'usage',usage:{inputTokens:10,outputTokens:20,cacheReadTokens:0,cacheWriteTokens:0}};
    yield {type:'finish',reason:{kind:seen.length===1?'max-tokens':'stop'}};
  }
}
ctx.llm.registerAdapter(['fixture'],new Adapter());
const costPolicy={provider:'fixture',model:'fixture',priceBasis:'synthetic smoke fixed rates',limitCny:5,maxInputTokens:128000,maxOutputTokens:16384,inputPerMillion:2,outputPerMillion:8};
installFull(ctx,{input:{maxRequests:4,maxTools:4,costPolicy},root:'.',stateFor:()=>entry,
  persist:(_entry,event,details)=>events.push({event,details:structuredClone(details)}),entries:new Map([[entry.id,entry]])});
try {
  for(let n=0;n<3;n++)for await(const _ of ctx.llm.stream({sessionId:entry.id,provider:'fixture',model:'fixture',purpose:'compaction',maxTokens:4096,
    messages:[{role:'user',content:[{type:'text',text:'Summarize the public task'}]}]})){}
  assert.deepEqual(seen.map(x=>x.maxTokens),[4096,8192,4096]);
  assert.ok(seen.every(x=>x.hasInstruction));assert.equal(entry.full.state.usage.requests,3);
  assert.equal(entry.full.state.cost.attempts,3);assert.equal(entry.full.state.cost.uncertainAttempts,0);
  assert.equal(entry.full.state.cost.pendingUpperCny,0);
  assert.equal(Object.values(entry.full.state.compactionRecovery.sessions)[0].truncated,false);
  const sources=['full-integration.mjs','compaction-request.mjs','budget.mjs'];
  const result={model_api_calls:0,scripted_adapter_dispatches:seen.length,native_DSH_runtime:'0.2.0-rc.2',node:process.version,
    sourceHashes:Object.fromEntries(sources.map(name=>[name,createHash('sha256').update(fs.readFileSync(new URL('../../src/'+name,import.meta.url))).digest('hex')])),
    actual_adapter_received:seen,usage:entry.full.state.usage,synthetic_cost_meter:entry.full.state.cost,
    compactionRecovery:entry.full.state.compactionRecovery,events,passed:true};
  fs.writeFileSync(new URL('native-compaction-smoke.json',import.meta.url),JSON.stringify(result,null,2)+'\n');
  console.log(JSON.stringify({passed:result.passed,model_api_calls:0,scripted_adapter_dispatches:3,maxTokens:seen.map(x=>x.maxTokens),request_count:entry.full.state.usage.requests}));
}finally{await ctx.fiber.dispose();}
