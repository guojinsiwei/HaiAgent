import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdir, mkdtempDisposable, readFile, readdir, realpath} from 'node:fs/promises';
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
import {condition, sha} from '../../experiment_records/tb-app-fork-20261225/release/conditions.mjs';
import {condition as sweCondition} from '../../experiment_records/dsh-v4-rs200-official-20261223-r2/conditions.mjs';
import * as plugin from '../src/plugin.mjs';

const goal = 'Identify which record explains the mismatch and check it.';
const witness = 'archived_observation_798125';
const route = {provider:'offline-fork', model:'fixture', maxTokens:16384};
const original = JSON.stringify([{tool:'bash',input:{command:'cat previous.txt'},
  status:'completed',result:witness}]);
const point = {goal_sha:sha(goal),prefix_hash:sha(original),tools:1};
function sweHistory() {
  const history=[{role:'system',content:'archived_controller_only'},{role:'user',content:goal}];
  const patch=sha('fixture patch');
  const raw=JSON.stringify({history,prefix:[{index:1,command:'cat previous.txt',
    result:{returncode:0,output:witness},scopeAfter:'sha256:'+patch}]});
  return sweCondition({history_hash:sha(JSON.stringify(history)),prefix_hash:sha(raw),tools:1,cut:1,patch},
    goal,raw,'delta_v4');
}
const plan = {
  task_model:{problem:'Find the mismatch',environment:'Record files',unknowns:['Which file changed?']},
  new_routes:['alpha','bravo'].map(name => ({
    hypothesis:name+' record changed',mechanism:'Isolate the '+name+' input',target:name+'.txt',
    steps:['Check '+name+'.txt against its reference','Explain the difference and verify it'],
    progress_signal:'Comparison gives a concrete difference',abandon_when:'The record matches',
    evidence_ids:[],evaluation:{disposition:'retain',suitability:0.8,reason:'Cheap independent test',evidence_ids:[]}
  })),
  existing_evaluations:{},reason:'Check a plausible input',evidence_ids:[],memory_use:[]
};

function firstPanel(messages) {
  const header = messages.find(m => m.source?.kind==='kz-state-update')?.content[0].text;
  assert.ok(header,'missing first Solver panel');
  return JSON.parse(header.slice(header.indexOf('\n')+1));
}

// Exercise the actual history middleware, pre-step ordering, role adapter and
// native dispatch. The shell and LLM themselves perform no external work.
async function replay(t, {prefix=true, invalid=false, swe=false}={}) {
  const previous = process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL = '3';
  t.after(() => {
    if(previous===undefined) delete process.env.HLD_PLANNER_PROTOCOL;
    else process.env.HLD_PLANNER_PROTOCOL=previous;
  });
  const dir = await mkdtempDisposable(path.join(tmpdir(),'delta-fork-start-'));
  t.after(() => dir.remove());
  const root = await realpath(dir.path);
  const workspace = path.join(root,'work'), auditDir = path.join(root,'audit');
  await mkdir(workspace);
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  for (const service of [LlmRuntime,SessionStore,SessionProjections,AgentRegistry]) await ctx.plugin(service);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  const commands = [], requests = [];
  ctx.tools.register({name:'bash',description:'Read a fixture record.',
    parameters:{type:'object',additionalProperties:true},isConcurrencySafe:()=>false,
    output:{schema:{type:'object',additionalProperties:true},render:(_args,r)=>[{type:'text',text:r.stdout.text}]},
    async execute({command}) {
      commands.push(command);
      return {kind:'foreground',exitCode:0,timedOut:false,aborted:false,signal:null,timeoutMs:10000,
        stdout:{text:'fresh observation '+commands.length,truncated:false},stderr:{text:'',truncated:false}};
    }});
  const history = swe ? sweHistory() : condition(point,goal,original,'delta_v4');
  if(prefix) await ctx.plugin(history.plugin);
  const {transcript} = history;
  await ctx.plugin(plugin,{workspace,auditDir,full:true,semanticPlannerEnabled:true,explorationEnabled:true,
    criticEnabled:true,monitorEnabled:true,semanticReconnaissanceSteps:3,routeDiversity:true,
    branchSeed:'a'.repeat(64),maxRequests:prefix?3:5,
    ...(prefix?{verifiedStart:{observationHash:sha(transcript),transcript,route}}:{})});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  let moves = 0;
  class Offline extends LlmAdapter {
    async resolveModel(provider,model) { return {provider,id:model,name:model}; }
    async *stream(opts) {
      const role = opts.sessionId.includes(':kz:') ? opts.sessionId.split(':').at(-2) : 'solver';
      requests.push({role,messages:structuredClone(opts.messages)});
      let block;
      if(role==='semantic_planner') block={type:'text',text:invalid?'{"truncated":':JSON.stringify(plan)};
      else if(role==='solver' && moves<(prefix?1:3)) {
        const first = firstPanel(opts.messages).semantic_planner.active_route;
        const command = first ? 'python compare.py '+first.target : 'cat record'+moves+'.txt';
        block={type:'tool-call',id:'fixture-'+(++moves),name:'bash',
          arguments:JSON.stringify({command,description:'Check a public record'})};
      } else block={type:'text',text:'Comparison complete.'};
      yield {type:'block-start',index:0,blockType:block.type};
      if(block.type==='tool-call') yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
      else yield {type:'text-delta',index:0,text:block.text};
      yield {type:'block-end',index:0,block};
      yield {type:'usage',usage:{inputTokens:2,outputTokens:3}};
      yield {type:'finish',reason:{kind:block.type==='tool-call'?'tool-calls':'stop'}};
    }
  }
  ctx.llm.registerAdapter([route.provider],new Offline());
  const agent=await ctx.agentLoop.create('verified-fork',{provider:route.provider,model:route.model},{cwd:workspace});
  const idle=new Promise(resolve=>{
    const off=ctx.on('agent/status',e=>{if(e.agent===agent && e.status==='idle'){off();resolve();}});
  });
  agent.followup(createUserMessage({source:{kind:'user'},content:[{type:'text',text:goal}]}));
  await idle;
  const file=(await readdir(auditDir)).find(name=>name.endsWith('.jsonl'));
  const events=(await readFile(path.join(auditDir,file),'utf8')).trim().split('\n').map(line=>JSON.parse(line));
  return {requests,commands,events,transcript};
}

for(const suite of ['TB/App','SWE']) test(suite+' history reaches the planner before Solver and its selected route owns the first native action',
  {timeout:25000}, async t=>{
    const {requests,commands,events,transcript}=await replay(t,{swe:suite==='SWE'});
    assert.deepEqual(requests.map(r=>r.role),['semantic_planner','solver','solver']);
    const payload=JSON.parse(requests[0].messages[0].content[0].text);
    assert.equal(payload.original_task,goal);
    assert.match(JSON.stringify(payload),new RegExp(witness));
    assert.deepEqual(payload.evidence,{});
    assert.doesNotMatch(JSON.stringify(requests),/archived_controller_only/);
    const first=requests[1].messages;
    assert.equal(first.flatMap(m=>m.content).filter(b=>b.text===transcript).length,1);
    assert.equal(JSON.stringify(first).split(witness).length-1,1);
    const panel=firstPanel(first), active=panel.semantic_planner.active_route;
    assert.deepEqual(panel.evidence,[]);
    assert.equal(panel.semantic_planner.phase,'solving');
    // The frozen seed draws 0.5812, which selects the second equally rated
    // proposal. A regression to greedy selection would always choose D1.
    assert.equal(active?.id,'D2');
    assert.equal(active.target,'bravo.txt');
    assert.equal(panel.route_action.route,active.id);
    assert.deepEqual(commands,['python compare.py '+active.target]);
    assert.deepEqual(events.filter(e=>e.event==='semantic_route_observation').map(e=>[e.route_id,e.evidence_id]),
      [[active.id,'E1']]);
    assert.match(JSON.stringify(requests[2].messages),/fresh observation 1/);
  });

test('malformed initial planning does not consume the first tool action or strand Solver',
  {timeout:25000}, async t=>{
    const {requests,commands,events}=await replay(t,{invalid:true});
    assert.deepEqual(requests.map(r=>r.role),['semantic_planner','solver','solver']);
    assert.ok(events.some(e=>e.event==='semantic_planner_unavailable'));
    assert.equal(firstPanel(requests[1].messages).semantic_planner.active_route,null);
    assert.deepEqual(commands,['cat record0.txt']);
    assert.match(JSON.stringify(requests[2].messages),/fresh observation 1/);
  });

test('without a verified prefix the first three observations still precede protocol 3 planning',
  {timeout:25000}, async t=>{
    const {requests,commands,events}=await replay(t,{prefix:false});
    assert.deepEqual(requests.map(r=>r.role),['solver','solver','solver','semantic_planner','solver']);
    assert.equal(firstPanel(requests[0].messages).semantic_planner.phase,'reconnaissance');
    assert.deepEqual(commands,['cat record0.txt','cat record1.txt','cat record2.txt']);
    const payload=JSON.parse(requests[3].messages[0].content[0].text);
    assert.deepEqual(Object.keys(payload.evidence),['E1','E2','E3']);
    assert.ok(!JSON.stringify(payload).includes(witness));
    const final=requests.at(-1).messages;
    assert.ok(events.some(e=>e.folded?.savedChars>0));
    assert.ok(final.some(m=>m.source?.kind==='kz-archived-panel'));
    assert.ok(final.filter(m=>m.source?.kind==='kz-state-update').length<=2);
    assert.match(JSON.stringify(final),/fresh observation 3/);
    assert.deepEqual(final.filter(m=>m.role==='tool').map(m=>m.toolCallId),['fixture-1','fixture-2','fixture-3']);
  });
