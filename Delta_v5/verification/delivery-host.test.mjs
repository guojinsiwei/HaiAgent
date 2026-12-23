import assert from 'node:assert/strict';
import test from 'node:test';
import path from 'node:path';
import {tmpdir} from 'node:os';
import {mkdtempDisposable, mkdir, readFile, writeFile} from 'node:fs/promises';
import {Context} from '@deepseek-ai/cordis';
import AgentRegistry, {agentEvents} from '@deepseek-ai/dsh-agent';
import AgentLoop from '@deepseek-ai/dsh-agent-loop';
import LlmRuntime, {createAssistantMessage, createUserMessage, LlmAdapter} from '@deepseek-ai/dsh-llm';
import {createScope} from '@deepseek-ai/dsh-scope';
import SessionStore, {Session} from '@deepseek-ai/dsh-session';
import SessionProjections from '@deepseek-ai/dsh-session-projection';
import SystemPrompt from '@deepseek-ai/dsh-system-prompt';
import ToolRuntime from '@deepseek-ai/dsh-tools';
import * as plugin from '../src/plugin.mjs';
import {evidenceMessage} from '../src/evidence-delivery.mjs';
import * as mother from '../../HLD_v7_paired_repair/src/plugin.mjs';
import {decodePanelDelta} from '../../HLD_v7_compact/verification/decode-panel-delta.mjs';

test('DSH delivers new evidence, re-anchors after compaction, and pages the original receipt on demand', async t => {
  const dir = await mkdtempDisposable(path.join(tmpdir(), 'mother-delta-test-'));
  t.after(() => dir.remove());
  const workspace = path.join(dir.path, 'work');
  await mkdir(workspace);
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  await ctx.plugin(LlmRuntime);
  await ctx.plugin(SystemPrompt, {});
  await ctx.plugin(ToolRuntime, {mode:'native'});
  const first = 'alpha_record_1775\n' + '0123456789'.repeat(1200) + '\nraw_tail_12994';
  const second = 'bravo_record_2938';
  const runs = [];
  ctx.tools.register({
    name:'bash', description:'Return one of two fixture records.',
    parameters:{type:'object', additionalProperties:true},
    output:{schema:{type:'object', additionalProperties:true},
      render:(_args, result) => [{type:'text', text:result.stdout.text}]},
    async execute({command}) {
      assert.ok(command === 'cat first.txt' || command === 'cat second.txt');
      runs.push(command);
      return {kind:'foreground', exitCode:0, timedOut:false, aborted:false, signal:null,
        stdout:{text:command === 'cat first.txt' ? first : second, truncated:false},
        stderr:{text:'', truncated:false}};
    }
  });
  await ctx.plugin(plugin, {workspace, auditDir:path.join(dir.path,'audit'), full:true,
    monitorEnabled:false, criticEnabled:false, semanticPlannerEnabled:false, explorationEnabled:false});
  const session = Session.create('evidence-session');
  const agent = {id:session.id, session, status:'running'};
  agent.ctx = createScope(ctx, agent).ctx;
  const events = agentEvents(ctx, agent);
  const signal = new AbortController().signal;
  const input = createUserMessage({content:[{type:'text',text:'Compare the public records.'}],source:{kind:'user'}});
  session.append('user/message',input,{surfaceOp:'append'});
  let step = 0, calls = 0;
  const tick = async () => {
    const position = {turn:1, step:++step, signal, messages:session.deriveMessages()};
    const decision = await events.waterfall('agent/pre-step',position,async () => ({kind:'enter', messages:[]}));
    assert.equal(decision.kind,'enter');
    for (const message of decision.messages) session.append('user/message',message,{surfaceOp:'append'});
    return decision.messages.filter(m => m.source?.kind === 'kz-state-update');
  };
  const tool = async (name,args) => {
    const result = await ctx.tools.execute({name, arguments:args, callId:'native-'+(++calls), agent, signal});
    assert.equal(result.isError,false, JSON.stringify(result));
    return result;
  };
  const content = messages => messages.flatMap(m => m.content.map(block => block.text)).join('\n');
  const answer = (text, interrupted = false) => {
    const message = createAssistantMessage({source:{provider:'fixture',model:'fixture'},content:[{type:'text',text}]});
    session.append('assistant/message', {turn:1, step, message, stream:[], ...(interrupted ? {interrupted:true} : {})},
      {surfaceOp:'append'});
  };
  const initial = await tick();
  assert.equal(initial[0].source.summary,'Full KZ panel');
  await tool('bash',{command:'cat first.txt',description:'Read first record'});
  const newFirst = content(await tick());
  assert.match(newFirst,/alpha_record_1775/);
  answer('I have read the first result.');
  await tool('bash',{command:'cat second.txt',description:'Read second record'});
  const newSecond = content(await tick());
  assert.match(newSecond,/bravo_record_2938/);
  assert.doesNotMatch(newSecond,/alpha_record_1775/);

  const retry = () => events.waterfall('agent/request',{turn:1,step,signal},async () => ({provider:'fixture',model:'fixture'}));
  await retry();
  answer('An interrupted attempt to read the new result', true);
  const seqs = session.surface.nodes.slice(1);
  const summary = createUserMessage({content:[{type:'text',text:'Two records were inspected.'}],source:{kind:'fixture-summary'}});
  session.append('user/message', summary, {surfaceOp:{op:'replace',startSeq:seqs[0],endSeq:seqs.at(-1)},sourceEventSeqs:seqs});
  await retry();
  const restored = session.deriveMessages().filter(m => m.source?.kind === 'kz-state-update');
  assert.equal(restored.length,1);
  assert.equal(restored[0].source.summary,'Full KZ panel');
  assert.match(content(restored),/E1/);
  assert.match(content(restored),/E2/);
  assert.doesNotMatch(content(restored),/alpha_record_1775/);
  assert.match(content(restored),/bravo_record_2938/);
  await retry();
  assert.equal(session.deriveMessages().filter(m => m.source?.kind === 'kz-state-update').length,1);

  let offset = 0, archived = '', pages = 0;
  do {
    const page = (await tool('kz_history',{id:'E1',offset})).value;
    assert.equal(page.id,'E1');
    assert.equal(page.offset,offset);
    assert.ok(page.text.length > 0 && page.text.length <= 8000);
    archived += page.text;
    assert.ok(page.next_offset === null || page.next_offset === archived.length);
    offset = page.next_offset;
    assert.ok(++pages < 20);
  } while (offset !== null);
  assert.ok(pages > 1);
  const raw = JSON.parse(archived);
  assert.equal(raw.native.value.stdout.text, first);
  assert.deepEqual(runs,['cat first.txt','cat second.txt']);
});

test('restoring a DSH journal retains acknowledgements and a child fork sends its own same-numbered receipt', async t => {
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  await ctx.plugin(SessionStore);
  const parent = ctx.sessions.create('receipt-parent');
  const childId = 'receipt-child';
  const parentRow = {id:'E1',tool:'bash',stdout:'parent only output'};
  const childRow = {...parentRow,stdout:'child only output'};
  const make = (session,row) => evidenceMessage({agent:{session}},JSON.stringify({evidence:[row]}),createUserMessage);
  const notice = make(parent,parentRow);
  assert.ok(notice.content[1].text.includes(parentRow.stdout));
  parent.append('user/message',notice,{surfaceOp:'append'});
  parent.append('assistant/message',{turn:1,step:1,stream:[],message:createAssistantMessage({
    source:{provider:'fixture',model:'fixture'},content:[{type:'text',text:'Read the parent record.'}]
  })},{surfaceOp:'append'});
  const resumed = Session.create(parent.id,parent.snapshotEvents(),parent.header,parent.inheritedEventCount);
  assert.equal(make(resumed,parentRow).content.length,1);
  const child = ctx.sessions.fork(parent,undefined,childId);
  assert.ok(child.inheritedEventCount > 0);
  const local = make(child,childRow);
  assert.equal(local.content.length,2);
  assert.ok(local.content[1].text.includes(childRow.stdout));
  assert.ok(!local.content[1].text.includes(parentRow.stdout));
});

async function solverTrace(t,work,auditDir,solverPlugin) {
  const ctx = new Context();
  t.after(() => ctx.fiber.dispose());
  for (const service of [LlmRuntime, SessionStore, SessionProjections, AgentRegistry]) await ctx.plugin(service);
  await ctx.plugin(SystemPrompt,{});
  await ctx.plugin(ToolRuntime,{mode:'native'});
  const shellRuns = [];
  ctx.tools.register({name:'bash',description:'Read a fixture record.',
    parameters:{type:'object',additionalProperties:true},isConcurrencySafe:() => false,
    output:{schema:{type:'object',additionalProperties:true},render:(_args,result) => [{type:'text',text:result.stdout.text}]},
    async execute({command}) {
      const file = {'cat first.txt':'first.txt','cat second.txt':'second.txt','cat third.txt':'third.txt'}[command];
      assert.ok(file);
      shellRuns.push(file);
      return {kind:'foreground',exitCode:0,timedOut:false,aborted:false,signal:null,timeoutMs:10000,
        stdout:{text:await readFile(path.join(work,file),'utf8'),truncated:false},stderr:{text:'',truncated:false}};
    }});
  await ctx.plugin(solverPlugin,{workspace:work,auditDir,full:true,criticEnabled:false,
    monitorEnabled:false,semanticPlannerEnabled:false,explorationEnabled:false,maxAdvisorCalls:0,maxRequests:8});
  await ctx.plugin(AgentLoop,{agents:[],maxParallelToolCalls:1});
  const requests = [];
  const schemas = [];
  const actions = [
    ['bash',{command:'cat first.txt',description:'Read the first sample'}],
    ['bash',{command:'cat second.txt',description:'Read the second sample'}],
    ['kz_history',{id:'E1',offset:0}],
    ['bash',{command:'cat third.txt',description:'Read the third sample'}],
    ['kz_history',{id:'E1',offset:0}]
  ];
  class Offline extends LlmAdapter {
    async resolveModel(provider,model) { return {provider,id:model,name:model}; }
    async *stream(opts) {
      const step=requests.length;
      requests.push(structuredClone(opts.messages));
      schemas.push(structuredClone(opts.tools));
      assert.ok(step<=actions.length,'unexpected solver call in fixed replay');
      const action=actions[step];
      const block=action ? {type:'tool-call',id:'scripted-'+step,name:action[0],arguments:JSON.stringify(action[1])}
        : {type:'text',text:'The second file contains the new value.'};
      yield {type:'block-start',index:0,blockType:block.type};
      if(action) yield {type:'tool-call-delta',index:0,id:block.id,name:block.name,argumentsDelta:block.arguments};
      else yield {type:'text-delta',index:0,text:block.text};
      yield {type:'block-end',index:0,block};
      yield {type:'usage',usage:{inputTokens:0,outputTokens:0}};
      yield {type:'finish',reason:{kind:action?'tool-calls':'stop'}};
    }
  }
  ctx.llm.registerAdapter(['offline-evidence'],new Offline());
  const agent=await ctx.agentLoop.create('evidence-loop',{provider:'offline-evidence',model:'fixed'},{cwd:work});
  const idle=new Promise(resolve => {
    const off=ctx.on('agent/status',event => { if(event.agent===agent && event.status==='idle') {off();resolve();} });
  });
  agent.followup(createUserMessage({source:{kind:'user'},content:[{type:'text',text:'Read and compare both public samples.'}]}));
  await idle;
  assert.equal(requests.length,6);
  assert.deepEqual(shellRuns,['first.txt','second.txt','third.txt']);
  return {requests,schemas};
}

test('the native model sees fresh stdout then an ID, and mother and candidate receive identical tool schemas, actions, public inputs and history pages', {timeout:25000}, async t => {
  const dir = await mkdtempDisposable(path.join(tmpdir(),'mother-delta-loop-'));
  t.after(() => dir.remove());
  const work = path.join(dir.path,'work');
  await mkdir(work);
  const marker = 'long_original_witness_6127';
  const original = 'start\n'+'x'.repeat(4200)+marker+'y'.repeat(5700)+'\nend';
  const other = 'new evidence 3842';
  const third = 'independent third observation 923';
  await writeFile(path.join(work,'first.txt'),original);
  await writeFile(path.join(work,'second.txt'),other);
  await writeFile(path.join(work,'third.txt'),third);
  const base=await solverTrace(t,work,path.join(dir.path,'mother'),mother);
  const candidate=await solverTrace(t,work,path.join(dir.path,'candidate'),plugin);
  const {requests}=candidate;
  const normalize=schemas=>schemas.map(tools=>tools.map(tool=>tool.name==='kz_history'?{...tool,description:'history'}:tool));
  assert.match(candidate.schemas[0].find(t=>t.name==='kz_history').description,/limit 1\.\.8000/);
  assert.deepEqual(normalize(candidate.schemas),normalize(base.schemas));
  const publicOrAssistant=messages => messages.filter(m=>m.source?.kind==='user'||m.role==='assistant')
    .map(m=>({role:m.role,content:m.content}));
  assert.deepEqual(requests.map(publicOrAssistant),base.requests.map(publicOrAssistant));
  const otherRuntime=messages => messages.flatMap(m=>m.source?.sections??[]).filter(s=>s.name!=='kz:evidence');
  assert.deepEqual(requests.map(otherRuntime),base.requests.map(otherRuntime));
  const decision = (messages,compact) => {
    let panel;
    for (const {source,content} of messages) {
      if (!compact && source?.kind === 'runtime-context') {
        const section=source.sections.find(s=>s.name==='kz:evidence');
        if (section) panel=JSON.parse(section.text);
      }
      if (source?.kind !== 'kz-state-update') continue;
      const text=content[0].text;
      const packet=JSON.parse(text.slice(text.indexOf('\n')+1));
      panel=source.summary==='KZ panel changes'?decodePanelDelta(panel,packet):packet;
    }
    assert.ok(panel?.semantic_planner && panel.subgoals && panel.budget);
    return [panel.semantic_planner,panel.subgoals,panel.subgoal_controller,panel.budget];
  };
  assert.deepEqual(requests.map(messages=>decision(messages,true)),
    base.requests.map(messages=>decision(messages,false)));
  const toolText=step => requests[step].filter(m=>m.role==='tool').map(m=>m.content.map(x=>x.text).join(''));
  assert.deepEqual(toolText(1),[original]);
  const afterSecond=toolText(2);
  assert.equal(afterSecond.length,2);
  assert.match(afterSecond[0],/E1/);
  assert.match(afterSecond[0],/kz_history/);
  assert.ok(!afterSecond[0].includes(marker));
  assert.equal(afterSecond[1],other);
  const requestPage=JSON.parse(toolText(3).at(-1));
  const parentPage=JSON.parse(base.requests[3].filter(m=>m.role==='tool').at(-1).content[0].text);
  assert.deepEqual(requestPage,parentPage);
  assert.equal(requestPage.id,'E1');
  assert.equal(requestPage.offset,0);
  assert.ok(requestPage.next_offset>0);
  assert.ok(requestPage.text.includes(marker));
  const priorPage=toolText(4)[2];
  assert.match(priorPage,/kz_history/);
  assert.match(priorPage,/E1/);
  assert.match(priorPage,/offset["']?\s*:\s*0/);
  assert.doesNotMatch(priorPage,new RegExp(marker));
  assert.equal(toolText(4).at(-1),third);
  assert.deepEqual(JSON.parse(toolText(5).at(-1)),requestPage);
});
