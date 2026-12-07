import assert from 'node:assert/strict';
import test from 'node:test';
import {mkdtemp,mkdir,readFile,readdir,realpath,writeFile} from 'node:fs/promises';
import path from 'node:path';
import {tmpdir} from 'node:os';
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

class TestShell extends LocalBash {
  async execute(spec) {
    const bash=process.platform==='win32'?'C:/Program Files/Git/bin/bash.exe':'/bin/bash';
    return this.executeArgv(spec,[bash,'-c',spec.command]);
  }
}
const nextCheck='Read the input length with the independent meter.';
function routeReply(p) {
  const id=p.next_route_id,previous=p.routes.find(r=>r.id===p.active_route_id);
  const changed=p.trigger?.kind==='monitor_stalled';
  const route={id,hypothesis:'Test measurement '+id,mechanism:changed?'Read the length directly':'Sample a slice '+id,
    target:'Input bounds',steps:['inspect input','check the result'],progress_signal:'Return a size measurement',
    abandon_when:'No new measurement',evidence_ids:[]};
  return {task_model:{problem:'measure length',environment:'local fixture',unknowns:['size']},routes:[route],
    reason:'Select a checkable measurement',evidence_ids:[],selected_route_id:id,
    ...(changed?{next_probe:{arguments:{command:'node meter.cjs length'},exploration:{hypothesis:'The input is non-empty',
      alternative:'The input is empty',measurement:'Length of the public file in characters',supports:{field:'stdout',metric:'length',op:'gt',value:0},
      refutes:{field:'stdout',metric:'length',op:'lte',value:0}}}}:{}),
    evaluations:[...p.routes,route].map(r=>({route_id:r.id,suitability:r.id===id?1:0.1,
      disposition:'retain',reason:'Investigate the chosen check',evidence_ids:[]})),
    contrast:previous?{dimension:'mechanism',previous:previous.mechanism,next:route.mechanism,reason:'Change measurement'}:null};
}
function solverPanel(messages) {
  const recent=messages.slice(messages.findLastIndex(m=>m.role==='assistant')+1);
  return recent.flatMap(m=>(m.source?.sections??[]).filter(s=>s.name==='kz:evidence').map(s=>JSON.parse(s.text)));
}

test('the real DSH host delivers the fresh monitor handoff once; a scripted solver changes the native measurement', {timeout:60000}, async()=>{
  const base=await realpath(await mkdtemp(path.join(tmpdir(),'hld-route-'))),work=path.join(base,'work'),auditDir=path.join(base,'audit');
  await mkdir(work);
  await writeFile(path.join(work,'public-input.txt'),'example');
  await writeFile(path.join(work,'meter.cjs'),
    "const s=require('fs').readFileSync('public-input.txt','utf8');console.log(process.argv[2]==='length'?JSON.stringify({length:s.length}):s.slice(Number(process.argv[2]))||'empty');");
  const ctx=new Context(), panels=[], seenPlans=[];
  let switched=false, probes=0, solverCalls=0;
  const protocol=process.env.HLD_PLANNER_PROTOCOL;
  delete process.env.HLD_PLANNER_PROTOCOL;
  try {
    for(const service of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(service);
    await ctx.plugin(SystemPrompt,{});await ctx.plugin(ToolRuntime,{mode:'native'});
    await ctx.plugin(LocalSubprocess);await ctx.plugin(TestShell,{cwd:work,timeoutMs:5000});
    await ctx.plugin(ShellEnv,{dshHome:path.join(base,'dsh')});
    await ctx.plugin(BashTool,{enableRunInBackground:false,promoteOnTimeout:false});
    await ctx.plugin(plugin,{workspace:work,auditDir,full:true,criticEnabled:false,monitorEnabled:true,monitorCooldown:1,
      semanticPlannerEnabled:true,explorationEnabled:true,semanticReconnaissanceSteps:1,semanticRouteWindow:60,semanticPlannerCooldown:1,maxRequests:80});
    await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
    class Script extends LlmAdapter {
      async resolveModel(provider,model){return {provider,id:model,name:model};}
      async *stream(options) {
        const role=options.sessionId.match(/:kz:(\w+):/)?.[1];
        let block;
        if(role) {
          const p=JSON.parse(options.messages[0].content[0].text);
          let reply;
          if(role==='semantic_planner') {seenPlans.push(p.trigger);reply=routeReply(p);}
          else if(role==='monitor') {
            const samples=Object.values(p.evidence).filter(r=>r.stdout?.trim()==='empty');
            const stalled=samples.length>=2;
            reply={verdict:stalled?'stalled':'progress',reason:stalled?'Different slice offsets repeatedly returned empty.':'Inspecting the fixture',
              evidence_ids:stalled?samples.slice(-2).map(r=>r.id):Object.keys(p.evidence).slice(-1),next_check:stalled?nextCheck:'Inspect the input',memories:[]};
          } else if(role==='advisor')reply={alternatives:[]};
          else throw new Error('Unexpected offline role '+role);
          block={type:'text',text:JSON.stringify(reply)};
        } else {
          const snapshots=solverPanel(options.messages);panels.push(snapshots);
          const latest=snapshots.at(-1)?.semantic_planner;
          let command;
          if(!solverCalls++)command='pwd';
          else if(!switched && latest?.route_check?.next_check===nextCheck && latest.active_route?.mechanism==='Read the length directly') {
            switched=true;command='node meter.cjs length';
          } else if(!switched && solverCalls<=16)command='node meter.cjs '+(50+probes++);
          block=command?{type:'tool-call',id:'native-'+solverCalls,name:'bash',arguments:JSON.stringify({command,description:'Measure the public input'})}
            :{type:'text',text:'End of the bounded fixture.'};
        }
        yield {type:'block-start',index:0,blockType:block.type};
        if(block.type==='text')yield {type:'text-delta',index:0,text:block.text};
        else yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
        yield {type:'block-end',index:0,block};yield {type:'usage',usage:{inputTokens:10,outputTokens:4}};
        yield {type:'finish',reason:{kind:block.type==='text'?'stop':'tool-calls'}};
      }
    }
    ctx.llm.registerAdapter(['offline-route'],new Script());
    const agent=await ctx.agentLoop.create('offline-route',{provider:'offline-route',model:'scripted'},{cwd:work});
    const idle=new Promise(resolve=>{const off=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){off();resolve();}});});
    agent.followup(createUserMessage({content:[{type:'text',text:'Measure the length of public-input.txt.'}],source:{kind:'user'}}));
    await idle;
    const file=(await readdir(auditDir)).find(f=>f.endsWith('.jsonl'));
    const events=(await readFile(path.join(auditDir,file),'utf8')).trim().split('\n').map(JSON.parse);
    assert.ok(seenPlans.some(p=>p.kind==='monitor_stalled'&&p.handoff?.next_check===nextCheck),JSON.stringify(seenPlans));
    assert.ok(switched,'the fresh Solver panel must carry the Monitor check and newly selected route');
    assert.ok(panels.every(x=>x.length===1),JSON.stringify(panels.map(x=>x.length)));
    const updates=events.filter(e=>e.event==='pre_step_context_update');
    assert.ok(updates.length>0 && updates.every(e=>e.delivery==='in_pending_snapshot'));
    const outcomes=events.filter(e=>e.event==='outcome').map(e=>e.evidence).filter(Boolean);
    assert.ok(outcomes.filter(e=>e.stdout.trim()==='empty').length>=2);
    const measurement=outcomes.find(e=>e.command==='node meter.cjs length');
    assert.deepEqual(JSON.parse(measurement.stdout),{length:7});assert.equal(measurement.exitCode,0);
    assert.ok(events.some(e=>e.event==='semantic_route_followup'&&e.evidence_id===measurement.id&&e.status==='different_receipt'));
    assert.ok(events.some(e=>e.event==='exploration_learning' && e.record.evidence_id===measurement.id &&
      e.record.kind==='route_probe' && e.record.status==='supported' && e.record.evidence[0].value===7));
  } finally {
    if(protocol===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=protocol;
    await ctx.fiber.dispose();
  }
});
