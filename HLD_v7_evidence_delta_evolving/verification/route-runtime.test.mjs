import test from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {mkdtempDisposable, mkdir, readFile, readdir, writeFile} from 'node:fs/promises';
import {Context} from '@deepseek-ai/cordis';
import {agentEvents} from '@deepseek-ai/dsh-agent';
import LlmRuntime from '@deepseek-ai/dsh-llm';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import {createScope} from '@deepseek-ai/dsh-scope';
import {Session} from '@deepseek-ai/dsh-session';
import * as plugin from '../src/plugin.mjs';
import {installFull} from '../src/full-integration.mjs';
import {FullTask} from '../src/full-task.mjs';
import {Policy, configuration} from '../src/policy.mjs';
import {createPolicy} from '../src/route-evolution.mjs';

const makePolicy = () => createPolicy({excludedTaskIds:['training-task'], rules:[{trigger:'monitor_stalled',axis:'mechanism'}]});

async function withEnv(values, run) {
  const old = Object.fromEntries(Object.keys(values).map(k => [k, process.env[k]]));
  const set = env => {
    for (const [k,v] of Object.entries(env)) {
      if (v === undefined) delete process.env[k];
      else process.env[k] = v;
    }
  };
  set(values);
  try { return await run(); } finally { set(old); }
}

test('plugin admission pins a trial, excludes development IDs, and checks the pin on resume', async () => {
  await using dir = await mkdtempDisposable(path.join(tmpdir(),'delta-policy-'));
  const workspace = path.join(dir.path,'task');
  const policyPath = path.join(dir.path,'policy.json');
  await mkdir(workspace);
  const candidate = makePolicy();
  await writeFile(policyPath,JSON.stringify(candidate));
  async function start(label, taskId, trial, source = policyPath) {
    const auditDir = path.join(dir.path,label);
    return withEnv({HLD_ROUTE_TASK_ID:taskId,HLD_ROUTE_TRIAL:trial,HLD_ROUTE_POLICY:source}, async () => {
      const ctx = new Context();
      try {
        await ctx.plugin(LlmRuntime);
        await ctx.plugin(SystemPrompt,{});
        await ctx.plugin(ToolRuntime,{mode:'native'});
        await ctx.plugin(plugin,{workspace,auditDir,semanticPlannerEnabled:true});
        const session = Session.create('in-process-test-session');
        const agent = {id:session.id,session,status:'running'};
        agent.ctx = createScope(ctx,agent).ctx;
        await agentEvents(ctx,agent).waterfall('agent/pre-step',
          {agent,turn:1,step:1,signal:new AbortController().signal,messages:[]},
          async () => ({kind:'enter',messages:[]}));
        const journal = (await readdir(auditDir)).find(f => f.endsWith('.jsonl'));
        const rows = (await readFile(path.join(auditDir,journal),'utf8')).trim().split('\n').map(JSON.parse);
        return rows.filter(r => r.event === 'route_evolution_context').at(-1);
      } finally { await ctx.fiber.dispose(); }
    });
  }
  assert.equal((await start('trial','new-task','1')).policy_id,candidate.id);
  assert.equal((await start('trial','other-task','1')).status,'resume_pin_mismatch');
  assert.equal((await start('ordinary','new-task',undefined)).status,'candidate_requires_trial');
  assert.equal((await start('excluded','training-task','1')).status,'excluded_task');
  assert.equal((await start('unidentified',undefined,'1')).status,'missing_task_id');
  assert.equal((await start('missing','new-task','1',path.join(dir.path,'missing.json'))).status,'invalid_policy');
});

test('existing planner receives the bounded hint, grounds a switch, and keeps ordinary planning at one request', async () => {
  await using dir = await mkdtempDisposable(path.join(tmpdir(),'delta-planner-'));
  const routePolicy = makePolicy();
  const cfg = configuration({semanticPlannerEnabled:true,monitorEnabled:false});
  const full = new FullTask(cfg);
  const entry = {id:'offline',full,routePolicy,policy:new Policy(cfg)};
  const prior = {id:'D1',status:'active',hypothesis:'bad conversion',target:'conversion',
    mechanism:'change parsing',steps:['inspect','test'],evidence_ids_observed:['E1','E2'],
    visited:true,executions:2,reviewed_at:0};
  Object.assign(full.planner.state,{active:'D1',phase:'solving',revision:1,nextRouteId:2,routes:[prior]});
  full.state.taskGoal = 'Fix the table renderer.';
  full.state.route = {provider:'offline',model:'fixture'};
  for (const id of prior.evidence_ids_observed) {
    full.state.evidence[id] = {id,tool:'bash',command:'run public test',stdout:'expected heading missing',stderr:'',
      semanticRoute:'D1',executed:true,complete:true,exitCode:1,checkStatus:'public_check_failed'};
  }
  full.planner.monitor({verdict:'stalled',evidence_ids:prior.evidence_ids_observed},full.state.evidence);
  const seen = [], audit = [];
  const ctx = {on(){},tools:{register(){}},llm:{async *stream(request) {
    const p = JSON.parse(request.messages[0].content[0].text);
    seen.push(p);
    const refs = ['E1','E2'];
    const next = {id:'D2',hypothesis:'missing render branch',mechanism:'check rendering',target:'renderer',
      steps:['inspect render input','check heading output'],progress_signal:'heading rendered',abandon_when:'input missing',evidence_ids:refs};
    const answer = {routes:[next],evaluations:['D1','D2'].map((id,i) => ({route_id:id,disposition:'retain',
      suitability:i===0?0.1:0.9,reason:'public evidence',evidence_ids:refs})),selected_route_id:'D2',
      evidence_ids:refs,reason:'test a different mechanism',contrast:{dimension:'mechanism',previous:prior.mechanism,next:next.mechanism,reason:'public check failed'}};
    yield {type:'block-end',block:{type:'text',text:JSON.stringify(answer)}};
    yield {type:'finish',reason:{kind:'stop'}};
  }}};
  const hooks = installFull(ctx,{root:dir.path,input:{},stateFor:()=>entry,entries:new Map(),
    persist:(_,event,detail)=>audit.push({event,...detail})});
  await withEnv({HLD_PLANNER_PROTOCOL:undefined,KZ_APPWORLD:undefined}, () =>
    hooks.beforeStep({agent:{},messages:[],signal:new AbortController().signal}));
  assert.equal(seen.length,1);
  assert.equal(seen[0].route_heuristic.preferred_axis,'mechanism');
  assert.ok(!JSON.stringify(seen[0]).includes('training-task'));
  const decision = audit.find(row=>row.event==='route_evolution_decision');
  assert.equal(decision?.policy_id,routePolicy.id);
  assert.equal(decision.route_id,'D2');
  assert.equal(decision.selected_axis,'mechanism');
});
