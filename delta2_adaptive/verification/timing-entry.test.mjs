import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable,mkdir,readFile,readdir,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {Context} from '@deepseek-ai/cordis';
import {agentEvents} from '@deepseek-ai/dsh-agent';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import {createScope} from '@deepseek-ai/dsh-scope';
import {Session} from '@deepseek-ai/dsh-session';
import * as plugin from '../src/plugin.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';

test('the installed DSH entry binds the same base config to native and active study arms; resume enforces the timing pin', async () => {
  await using dir = await mkdtempDisposable(path.join(tmpdir(),'delta-review-entry-'));
  const workspace = path.join(dir.path,'workspace');
  const file = path.join(dir.path,'policy.json');
  await mkdir(workspace);
  const fixedReviewPolicy=JSON.parse(await readFile(new URL('../policies/fixed.json',import.meta.url),'utf8'));
  assert.deepEqual(fixedReviewPolicy,{version:2,stallThreshold:3});
  await writeFile(file,JSON.stringify(fixedReviewPolicy));
  async function launch(run,policyFile) {
    const ctx=new Context(), auditDir=path.join(dir.path,run);
    try {
      await ctx.plugin(LlmRuntime); await ctx.plugin(SystemPrompt,{}); await ctx.plugin(ToolRuntime,{mode:'native'});
      await ctx.plugin(plugin,{workspace,auditDir,semanticPlannerEnabled:true,deltaReviewPolicy:policyFile});
      const session=Session.create('timing-entry'), agent={id:session.id,session,status:'running'};
      agent.ctx=createScope(ctx,agent).ctx;
      await agentEvents(ctx,agent).waterfall('agent/pre-step',
        {agent,turn:1,step:1,signal:new AbortController().signal,messages:[]},async()=>({kind:'enter',messages:[]}));
      const journal=(await readdir(auditDir)).find(name=>name.endsWith('.jsonl'));
      const checkpoint=JSON.parse(await readFile(path.join(auditDir,journal.slice(0,-1)),'utf8'));
      const events=(await readFile(path.join(auditDir,journal),'utf8')).trim().split('\n').map(JSON.parse);
      assert.ok(events.some(e=>e.event==='delta_review_policy_loaded' && e.policyId===checkpoint.reviewTimingPin.policyId));
      return checkpoint.reviewTimingPin;
    } finally {
      await ctx.fiber.dispose();
    }
  }
  const native=await launch('native',undefined), fixed=await launch('fixed',file);
  assert.equal(native.policyId,'native');
  assert.equal(fixed.policyId,reviewPolicyId(fixedReviewPolicy));
  assert.deepEqual(fixed.policy,fixedReviewPolicy);
  assert.equal(native.baseConfigId,fixed.baseConfigId);
  assert.equal(native.sourceHash,fixed.sourceHash);
  assert.deepEqual(await launch('fixed',file),fixed);
  await writeFile(file,JSON.stringify({version:1,stallThreshold:3}));
  await assert.rejects(launch('fixed',file),/configuration mismatch/);
});
