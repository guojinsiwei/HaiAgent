import assert from 'node:assert/strict';
import {mkdtemp, mkdir, readFile, readdir, realpath, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {Context} from '@deepseek-ai/cordis';
import LlmRuntime, {LlmAdapter, createUserMessage} from '@deepseek-ai/dsh-llm';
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
import * as candidate from '../src/plugin.mjs';

async function submit(t, task, plan, {checks=false,criticRequests=2}={}) {
  const dir=await realpath(await mkdtemp(path.join(tmpdir(),'paired-review-')));
  t.after(()=>rm(dir,{recursive:true,force:true}));
  const workspace=path.join(dir,'work');
  await mkdir(workspace);
  await writeFile(path.join(workspace,'result.txt'),'sample');
  const ctx=new Context();
  t.after(()=>ctx.fiber.dispose());
  for(const p of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(p);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  const shellCommands=[];
  if(checks) {
    await writeFile(path.join(workspace,'label.txt'),'green\n');
    await writeFile(path.join(workspace,'word.cjs'),[
      "const assert=require('node:assert/strict');",
      "const actual=require('node:fs').readFileSync(process.argv[2],'utf8').trim();",
      'assert.equal(actual,process.argv[3]);',
      'console.log(actual);'
    ].join('\n'));
    class TestShell extends LocalBash {
      async execute(spec) {
        shellCommands.push(spec.command);
        const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
        return this.executeArgv(spec,[bash,'-c',spec.command]);
      }
    }
    await ctx.plugin(LocalSubprocess);
    await ctx.plugin(TestShell,{cwd:workspace,timeoutMs:5000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(dir,'dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
  }
  await ctx.plugin(candidate,{workspace,auditDir:path.join(dir,'audit'),full:true,criticEnabled:true,
    monitorEnabled:false,semanticPlannerEnabled:false,explorationEnabled:false});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const plans=[],solver=[];
  class Offline extends LlmAdapter {
    async resolveModel(provider,model){return {provider,id:model,name:model};}
    async *stream(req) {
      let text='Submitting the current result.';
      if(req.sessionId.includes(':kz:critic:')) {
        const payload=JSON.parse(req.messages[0].content[0].text);
        plans.push(payload);
        assert.ok(plans.length<=criticRequests);
        text=JSON.stringify(plan(payload));
      }else{
        solver.push(JSON.stringify(req.messages));
        assert.ok(solver.length<=2);
      }
      yield {type:'block-start',index:0,blockType:'text'};
      yield {type:'text-delta',index:0,text};
      yield {type:'block-end',index:0,block:{type:'text',text}};
      yield {type:'usage',usage:{inputTokens:1,outputTokens:1}};
      yield {type:'finish',reason:{kind:'stop'}};
    }
  }
  ctx.llm.registerAdapter(['offline'],new Offline());
  const agent=await ctx.agentLoop.create('audit',{provider:'offline',model:'fixture'},{cwd:workspace});
  const idle=new Promise(resolve=>{
    const off=ctx.on('agent/status',event=>{if(event.agent===agent && event.status==='idle'){off();resolve();}});
  });
  agent.followup(createUserMessage({content:[{type:'text',text:task}],source:{kind:'user'}}));
  await idle;
  const auditDir=path.join(dir,'audit');
  const log=(await readdir(auditDir)).find(name=>name.endsWith('.jsonl'));
  const events=(await readFile(path.join(auditDir,log),'utf8')).trim().split('\n').map(JSON.parse);
  return {plans,solver,events,shellCommands};
}

test('rejected criterion edits never become Solver repair instructions', {timeout:30000}, async t=>{
  const task='Save result.txt.\nMeet all the following conditions:\n1. Own at least one device.\n2. Among all devices, one records data.';
  const {plans,solver}=await submit(t,task,p=>({
    decision:'revise',reason_kind:'repair_implementation',gaps:[],checks:[],
    next_step:'UNSUPPORTED_REWRITE',
    new_gaps:[{detail:'Criterion 2 requires a rewrite.',obligation_id:'change',
      requirement_ref:p.requirement_catalog.find(q=>q.criterion_number==='1').id}]
  }));
  assert.equal(plans.length,2);
  assert.match(plans[0].scope_check,/two different entities/);
  assert.match(plans[1].previous_review_error,/condition 2/);
  assert.deepEqual(plans[1].existing_gaps,[]);
  assert.equal(solver.length,2);
  assert.match(solver[1],/does not cite its text/);
  assert.doesNotMatch(solver[1],/UNSUPPORTED_REWRITE/);
});

test('the asynchronous endpoint reaches the existing reviewer and its Solver follow-up', {timeout:30000}, async t=>{
  const task='Save result.txt. Implement an async runner. On interrupt complete cleanup.';
  const {plans,solver}=await submit(t,task,()=>({
    decision:'revise',reason_kind:'missing_information',gaps:['Check the specified endpoint.'],
    next_step:'Exercise the public interrupt behavior.',checks:[]
  }));
  assert.equal(plans.length,1);
  assert.match(plans[0].transition_check.probe,/after it resumes/);
  assert.equal(solver.length,2);
  assert.match(solver[1],/after it resumes/);
});

test('a single citation correction reuses both native read-only receipts at submission', {timeout:30000}, async t=>{
  const task='# Requirements\n- Save the word sample in result.txt.\n- Save the word green in label.txt.';
  const files=['result.txt','label.txt'],words=['sample','green'];
  const result=await submit(t,task,p=>{
    const catalog=p.requirement_catalog;
    if(p.stage==='plan_checks'){
      return {decision:'revise',gaps:[],checks:catalog.map(({id},i)=>({
        arguments:{command:'node word.cjs '+files[i]+' '+words[i],description:'Compare '+files[i]+' to the task specification'},
        stdout_contains:[words[i]],requirement_refs:[id],
        provenance:{author:'task',kind:'public_spec',expected_rule:words[i],
          sources:[{kind:'task',requirement_ref:id}],independence:'The original task provides the expected word.'}
      }))};
    }
    if(p.stage==='verdict'){
      const ids=p.actual_check_observations.map(r=>r.evidence_id);
      return {decision:'accept',checks:[],gaps:[],gap_updates:[],
        requirement_refs:catalog.map(q=>q.id),
        requirement_evidence:catalog.map((q,i)=>({requirement_ref:q.id,evidence_ids:i===0?ids:[ids[1]],
          reason:'Observed the requested word in '+files[i]+'.'}))};
    }
    assert.equal(p.stage,'correct_bindings');
    const [first]=p.actual_check_observations;
    assert.deepEqual(p.proposed.corrections,[{kind:'requirement',id:catalog[0].id,evidence_ids:[first.evidence_id]}]);
    return {decision:'confirm',corrections:[{...p.proposed.corrections[0],
      reason:first.evidence_id+' shows the requested word sample in result.txt.'}]};
  },{checks:true,criticRequests:3});
  const diagnostic=result.events.filter(e=>['critic_review','critic_unavailable','critic_binding_correction'].includes(e.event));
  assert.deepEqual(result.plans.map(p=>p.stage),['plan_checks','verdict','correct_bindings'],JSON.stringify(diagnostic));
  assert.equal(result.shellCommands.length,2);
  const outcomes=result.events.filter(e=>e.event==='outcome').map(e=>e.evidence);
  assert.deepEqual(outcomes.map(r=>[r.exitCode,r.stdout.trim()]),[[0,'sample'],[0,'green']]);
  assert.equal(new Set(outcomes.map(r=>r.callId)).size,2);
  assert.deepEqual(result.events.filter(e=>e.event==='critic_binding_correction').map(e=>e.applied),[true]);
  const reviews=result.events.filter(e=>e.event==='critic_review');
  assert.deepEqual(reviews.map(e=>e.accepted),[true]);
  assert.deepEqual(reviews[0].verdict.requirement_evidence.map(row=>row.evidence_ids),outcomes.map(row=>[row.id]));
  assert.equal(reviews[0].officialSuccess,null);
  assert.equal(result.solver.length,1);
});
