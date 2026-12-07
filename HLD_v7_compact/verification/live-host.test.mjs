import assert from 'node:assert/strict';
import {mkdtemp,mkdir,readFile,realpath,writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {Context} from '@deepseek-ai/cordis';
import AgentRegistry from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import LlmRuntime,{createUserMessage,LlmAdapter} from '@deepseek-ai/dsh-llm';
import SessionStore from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import * as plugin from '../src/plugin.mjs';
import {decodePanelDelta} from './decode-panel-delta.mjs';

test('real DSH Solver receives reconstructible panels and original user and tool content', {timeout:20000},async t=>{
  const root=await realpath(await mkdtemp(path.join(tmpdir(),'hld-real-solver-')));
  const work=path.join(root,'workspace');
  await mkdir(work);
  const task='Compare the two public records and report which one changed.';
  const outputs=['first record: {{intact}} = 37\n','second record: {{intact}} = 39\n'];
  const filenames=['first.txt','second.txt'];
  await Promise.all(filenames.map((f,i)=>writeFile(path.join(work,f),outputs[i])));
  await writeFile(path.join(work,'assignment.md'),task);
  const ctx=new Context();
  t.after(()=>ctx.fiber.dispose());
  for(const service of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry])await ctx.plugin(service);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  const renders=[];
  ctx.tools.register({
    name:'bash',description:'Read one of the two local fixture files.',
    parameters:{type:'object',properties:{command:{type:'string'},description:{type:'string'}},required:['command']},
    output:{schema:{type:'object',additionalProperties:true},render:(_args,result)=>[{type:'text',text:result.stdout.text}]},
    async execute(args) {
      const file=filenames.find(name=>args.command==='cat '+name);
      assert.ok(file);
      const text=await readFile(path.join(work,file),'utf8');
      renders.push(text);
      return {kind:'foreground',exitCode:0,timedOut:false,aborted:false,signal:null,timeoutMs:10000,
        stdout:{text,truncated:false},stderr:{text:'',truncated:false}};
    },isConcurrencySafe:()=>false
  });
  await ctx.plugin(plugin,{workspace:work,auditDir:path.join(root,'audit'),taskInstructionPath:'assignment.md',
    full:true,semanticPlannerEnabled:true,semanticReconnaissanceSteps:10,
    criticEnabled:false,monitorEnabled:false,maxAdvisorCalls:0,maxRequests:3});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const requests=[];
  class Offline extends LlmAdapter {
    async resolveModel(provider,model){return {provider,id:model,name:model};}
    async *stream(options) {
      const i=requests.length;
      requests.push(structuredClone(options.messages));
      assert.ok(i<3,'unexpected fourth Solver request');
      const block=i<2?{type:'tool-call',name:'bash',id:'local-'+i,
        arguments:JSON.stringify({command:'cat '+filenames[i],description:'Read record '+(i+1)})}
        :{type:'text',text:'The second value changed from 37 to 39.'};
      yield {type:'block-start',index:0,blockType:block.type};
      if(i<2)yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
      else yield {type:'text-delta',index:0,text:block.text};
      yield {type:'block-end',index:0,block};
      yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};
      yield {type:'finish',reason:{kind:i<2?'tool-calls':'stop'}};
    }
  }
  ctx.llm.registerAdapter(['offline-live-panel'],new Offline());
  const agent=await ctx.agentLoop.create('live-panels',{provider:'offline-live-panel',model:'scripted'},{cwd:work});
  const idle=new Promise(resolve=>{
    const stop=ctx.on('agent/status',e=>{if(e.agent===agent&&e.status==='idle'){stop();resolve();}});
  });
  agent.followup(createUserMessage({content:[{type:'text',text:task}],source:{kind:'user'}}));
  await idle;
  assert.equal(requests.length,3);
  assert.deepEqual(renders,outputs);
  let sawDelta=false,sawEvidenceWindow=false;
  for(const [step,messages] of requests.entries()) {
    assert.deepEqual(messages.find(m=>m.source?.kind==='user')?.content,[{type:'text',text:task}]);
    const runtime=messages.flatMap(m=>m.source?.sections??[]).filter(s=>s.name==='kz:evidence');
    assert.ok(runtime.length>0);
    assert.ok(runtime.every(s=>s.text==='Current KZ evidence and role state are in the latest KZ panel and its updates.'));
    const notices=messages.filter(m=>m.source?.kind==='kz-state-update');
    let panel=null;
    for(const m of notices) {
      const text=m.content[0].text,update=JSON.parse(text.slice(text.indexOf('\n')+1));
      if(m.source.summary==='Full KZ panel')panel=update;
      else {
        assert.equal(m.source.summary,'KZ panel changes');
        panel=decodePanelDelta(panel,update);sawDelta=true;
        if(update.evidence_window)sawEvidenceWindow=true;
      }
    }
    assert.ok(panel);
    assert.ok(JSON.stringify(panel.task).includes('assignment.md'));
    const native=messages.filter(m=>m.role==='tool');
    assert.deepEqual(native.map(m=>m.content),outputs.slice(0,step).map(text=>[{type:'text',text}]));
    if(step)assert.ok(JSON.stringify(panel).includes('E'+step),'latest recovery evidence absent');
  }
  assert.ok(sawDelta);
  assert.ok(sawEvidenceWindow,'expected an actual window update in the adapter input');
});
