import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdir, mkdtempDisposable, readdir, readFile, realpath, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {Context} from '@deepseek-ai/cordis';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import LlmRuntime, {LlmAdapter, createUserMessage} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import * as plugin from '../src/plugin.mjs';

const diagnosis = {
  verdict:'unknown', hypothesis:'The selected input may still be the default.',
  check:'Compare the selected filename with the configured input.',
  difference:'This tests file selection instead of numeric parsing.', evidence_ids:['E5']
};
const evaluation = {suitability:0.85, disposition:'retain', reason:'Inspect the public selector.', evidence_ids:['E1']};
function plan(first) {
  return {
    task_model:{problem:'Find the selected input', environment:'Public text files', unknowns:['File selection']},
    new_routes:first ? [{
      hypothesis:'The input is selected by configuration.', mechanism:'Check the configured source.',
      target:'Public selector', steps:['Read the configuration.', 'Compare the selected name.'],
      progress_signal:'File selection established', abandon_when:'Selector is ignored',
      evidence_ids:['E1'], evaluation
    }] : [],
    existing_evaluations:first ? {} : {D1:{...evaluation,evidence_ids:['E5']}},
    reason:'Read the active selection.', evidence_ids:[first?'E1':'E5'],
    ...(!first && {diagnosis})
  };
}

// Inspect the actual model-bound panel, including replacements sent over Delta's wire format.
function activeRoute(messages) {
  let planner;
  for (const m of messages) {
    if (m.source?.kind !== 'kz-state-update') continue;
    const text=m.content[0].text;
    const packet=JSON.parse(text.slice(text.indexOf('\n')+1));
    if (m.source.summary !== 'KZ panel changes') planner=packet.semantic_planner;
    else if (packet.remove.includes('semantic_planner')) planner=undefined;
    else if (packet.replace.semantic_planner) planner=packet.replace.semantic_planner;
  }
  return planner?.active_route;
}

async function replay(t,script,reply,config) {
  const prior=process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL='3';
  t.after(()=>{if (prior===undefined) delete process.env.HLD_PLANNER_PROTOCOL; else process.env.HLD_PLANNER_PROTOCOL=prior;});
  await using dir=await mkdtempDisposable(path.join(await realpath(tmpdir()),'delta-v3-wire-'));
  const workspace=path.join(dir.path,'workspace'), auditDir=path.join(dir.path,'audit');
  const policy=path.join(dir.path,'policy.json');
  await mkdir(workspace);
  await writeFile(policy,JSON.stringify({version:2,stallThreshold:3}));
  const ctx=new Context();
  t.after(()=>ctx.fiber.dispose());
  for (const service of [LlmRuntime, SessionStore, SessionProjections, AgentRegistry]) await ctx.plugin(service);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  const commands=[];
  ctx.tools.register({name:'bash', description:'Read an offline fixture.', parameters:{type:'object',additionalProperties:true},
    output:{schema:{type:'object',additionalProperties:true},render:(_,result)=>[{type:'text',text:result.stdout.text}]},
    async execute({command}) {
      commands.push(command);
      return {kind:'foreground',exitCode:0,timedOut:false,aborted:false,signal:null,timeoutMs:10000,
        stdout:{text:command==='pwd'?workspace:'file selection field '+commands.length,truncated:false},stderr:{text:'',truncated:false}};
    }});
  await ctx.plugin(plugin,{workspace,auditDir,enabled:true,full:true,semanticPlannerEnabled:true,
    semanticReconnaissanceSteps:1,semanticRouteWindow:4,monitorEnabled:false,criticEnabled:true,deltaReviewPolicy:policy,
    maxRequests:20,...config});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const roles=[], solver=[], plans=[];
  class Offline extends LlmAdapter {
    async resolveModel(provider,model) { return {provider,id:model,name:model}; }
    async *stream(opts) {
      const role=opts.sessionId.includes(':kz:') ? opts.sessionId.split(':').at(-2) : 'solver';
      roles.push(role);
      let block;
      if (role==='solver') {
        solver.push({route:activeRoute(opts.messages),tools:opts.tools.map(x=>x.name),text:JSON.stringify([opts.system,opts.messages])});
        const n=solver.length;
        block=n<=script.length ? {type:'tool-call',id:'read-'+n,name:'bash',
          arguments:JSON.stringify({command:script[n-1],description:'Read the configuration or its location.'})}
          : {type:'text',text:'The selected input is the default.'};
      } else if (role==='semantic_planner') {
        plans.push({system:opts.system,payload:JSON.parse(opts.messages[0].content[0].text)});
        block={type:'text',text:JSON.stringify(reply(plans.length))};
      } else {
        block={type:'text',text:JSON.stringify({decision:'revise',reason_kind:'missing_capability',
          next_step:'Inspect the public selector.',requirements:[],gaps:['The active input still needs verification.'],checks:[]})};
      }
      const tool=block.type==='tool-call';
      yield {type:'block-start',index:0,blockType:block.type};
      yield tool?{type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments}
        :{type:'text-delta',index:0,text:block.text};
      yield {type:'block-end',index:0,block};
      yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};
      yield {type:'finish',reason:{kind:tool?'tool-calls':'stop'}};
    }
  }
  ctx.llm.registerAdapter(['offline-v3'],new Offline());
  const agent=await ctx.agentLoop.create('wire',{provider:'offline-v3',model:'fixed'},{cwd:workspace});
  const idle=new Promise(resolve=>{
    const off=ctx.on('agent/status',e=>{if (e.agent===agent&&e.status==='idle') {off();resolve();}});
  });
  agent.followup(createUserMessage({source:{kind:'user'},content:[{type:'text',text:'Identify the selected input using the public configuration files.'}]}));
  await idle;
  const journal=(await readdir(auditDir)).find(f=>f.endsWith('.jsonl'));
  const events=(await readFile(path.join(auditDir,journal),'utf8')).trim().split('\n').map(JSON.parse);
  assert.deepEqual(commands,script);
  assert.deepEqual(events.filter(e=>e.event==='request_admitted').map(e=>e.role),roles);
  assert.deepEqual(roles.filter(r=>r!=='solver'),[...plans.map(()=>'semantic_planner'),'critic']);
  assert.ok(solver.every(s=>s.tools.includes('kz_history') && !s.tools.includes('kz_consult')));
  assert.ok(solver.every(s=>!s.text.includes('kz_consult')));
  assert.ok(events.some(e=>e.event==='role_request' && e.role==='critic' && e.payload.stage==='plan_checks'));
  assert.equal(solver[1].route?.id,'D1');
  assert.equal(solver[1].route.review,undefined);
  assert.equal(events.filter(e=>e.event==='planner_diagnosis').length,1);
  return {events,solver,plans};
}

const diagnosisRequested = p=>p.system.includes('"diagnosis":');
test('ordinary planning omits diagnosis, extended inspection folds it into the next review and keeps the route',
  {timeout:25000}, async t => {
  const {plans,solver,events}=await replay(t,[1,2,3,4,5].map(i=>'cat input'+i+'.txt'),
    n=>plan(n===1),{diagnosticAdvisorThreshold:5});
  assert.deepEqual(plans.map(p=>p.payload.trigger.kind),['initial','route_window']);
  assert.deepEqual(plans.map(diagnosisRequested),[false,true]);
  assert.equal(plans[1].payload.evidence.E5.complete,true);
  assert.equal(plans[1].payload.alarm.trigger,'extended_diagnosis');
  assert.deepEqual(plans[1].payload.alarm.evidence_ids,['E3','E4','E5']);
  assert.equal(solver[5].route?.id,'D1');
  assert.equal(solver[5].route.review.revision,2);
  assert.equal(solver[5].route.review.origin,'explicit');
  for (const [field,value] of Object.entries(diagnosis)) assert.deepEqual(solver[5].route.review[field],value,field);
  assert.ok(events.some(e=>e.event==='planner_diagnosis' && JSON.stringify(e).includes(diagnosis.check)));
});

test('a repeated observation loop excludes the highest-ranked stalled route and the next clean review clears its hint',
  {timeout:25000}, async t=>{
  const stalled={...diagnosis,verdict:'stalled',evidence_ids:['E2','E3','E4']};
  const script=['cat input1.txt','pwd','pwd','pwd','cat active.txt','cat secondary.txt','cat local.txt','cat global.txt'];
  const {events,solver,plans}=await replay(t,script,n=>{
    if (n===1) return plan(true);
    if (n===2) return {
      reason:'Repeated paths cannot establish which source was selected.',evidence_ids:stalled.evidence_ids,
      existing_evaluations:{D1:{...evaluation,suitability:1}},
      new_routes:[{
        hypothesis:'The active file overrides the default.',mechanism:'Compare the two source files.',
        target:'Active file',steps:['Read the active file.', 'Compare against the default.'],
        progress_signal:'Override established',abandon_when:'Active file is missing',
        evidence_ids:['E4'],evaluation:{...evaluation,suitability:0.6,evidence_ids:['E4']}
      }],
      contrast:{dimension:'mechanism',reason:'Inspect the selected file instead of locating the configuration.'},
      diagnosis:stalled
    };
    return {new_routes:[],existing_evaluations:{D2:{...evaluation,evidence_ids:['E8']}},
      reason:'The public files are now visible.',evidence_ids:['E8']};
  },{semanticPlannerCooldown:3});
  assert.deepEqual(plans.map(p=>p.payload.trigger.kind),['initial','repeated_observation_loop','route_window']);
  assert.deepEqual(plans.map(diagnosisRequested),[false,true,false]);
  assert.deepEqual(plans[1].payload.trigger.evidence_ids,stalled.evidence_ids);
  assert.equal(plans[1].payload.alarm,null);
  assert.equal(solver[4].route.id,'D2');
  assert.deepEqual(solver[4].route.review,{revision:2,origin:'explicit',...stalled});
  assert.equal(solver[8].route.id,'D2');
  assert.equal(solver[8].route.review,undefined);
  assert.deepEqual(events.filter(e=>e.event==='semantic_plan_accepted').map(e=>e.active),['D1','D2','D2']);
  assert.deepEqual(events.filter(e=>e.event==='semantic_route_switched').map(e=>[e.from,e.to]),[['D1','D2']]);
});
