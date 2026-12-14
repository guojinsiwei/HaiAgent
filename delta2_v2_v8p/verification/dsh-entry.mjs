// Real DSH lifecycle with no model, tool execution or credential.
import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,mkdir,readFile,readdir} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {fileURLToPath} from 'node:url';
import {Context} from '@deepseek-ai/cordis';
import {agentEvents} from '@deepseek-ai/dsh-agent';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import {createScope} from '@deepseek-ai/dsh-scope';
import {Session} from '@deepseek-ai/dsh-session';
import * as plugin from '../src/plugin.mjs';
import {policy,policyId} from '../src/fixed-profile.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import tb2 from '../profiles/tb2-gpt.json' with {type:'json'};

test('DSH registers the fixed arm by default, restores it and rejects changed budgets',async()=>{
  await using tmp=await mkdtempDisposable(path.join(tmpdir(),'delta2-fixed-'));
  const workspace=path.join(tmp.path,'work'),auditDir=path.join(tmp.path,'audit');
  await mkdir(workspace);
  const session=Session.create('delta2-fixed');
  const oldProtocol=process.env.HLD_PLANNER_PROTOCOL;
  async function start(extra={}){
    const ctx=new Context();
    try{
      await ctx.plugin(LlmRuntime);
      await ctx.plugin(SystemPrompt,{});
      await ctx.plugin(ToolRuntime,{mode:'native'});
      await ctx.plugin(plugin,{workspace,auditDir,...tb2,...extra});
      const agent={id:session.id,session,status:'running'};
      agent.ctx=createScope(ctx,agent).ctx;
      await agentEvents(ctx,agent).waterfall('agent/pre-step',
        {agent,turn:1,step:1,signal:new AbortController().signal,messages:[]},
        async()=>({kind:'enter',messages:[]}));
      const journal=(await readdir(auditDir)).find(n=>n.endsWith('.jsonl'));
      const events=(await readFile(path.join(auditDir,journal),'utf8')).trim().split('\n').map(JSON.parse);
      const saved=JSON.parse(await readFile(path.join(auditDir,journal.slice(0,-1)),'utf8'));
      const pin=saved.reviewTimingPin;
      assert.equal(pin.workflowId,seedWorkflow().id);
      assert.equal(pin.policyId,policyId);
      assert.deepEqual(pin.policy,policy);
      assert.equal(pin.sourceHash,workflowSourceIdentity().sourceHash);
      assert.equal(pin.plannerProtocol,3);
      assert.equal(pin.monitorEnabled,false);
      assert.equal(pin.semanticPlannerEnabled && pin.criticEnabled && pin.explorationEnabled,true);
      assert.equal(saved.full.monitorCalls,0);
      assert.equal(saved.full.usage.requests,0);
      assert.equal(saved.full.usage.tools,0);
      assert.equal(events.findLast(e=>e.event==='delta_review_policy_loaded').policyId,policyId);
      return {pin,restored:events.some(e=>e.event==='restored')};
    }finally{await ctx.fiber.dispose();}
  }
  const first=await start();
  assert.equal(first.restored,false);
  const second=await start({deltaReviewPolicy:fileURLToPath(new URL('../profiles/incumbent.json',import.meta.url))});
  assert.equal(second.restored,true);
  assert.deepEqual(first.pin,second.pin);
  assert.equal(process.env.HLD_PLANNER_PROTOCOL,oldProtocol);
  await assert.rejects(start({maxRequests:399}),/configuration mismatch/);
});
