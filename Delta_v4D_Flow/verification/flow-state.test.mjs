import assert from 'node:assert/strict';
import test from 'node:test';
import {Session} from '@deepseek-ai/dsh-session';
import {createUserMessage,createAssistantMessage} from '@deepseek-ai/dsh-llm';
import {solverView,panelPage} from '../src/solver-flow.mjs';
import {evidenceMessage} from '../src/evidence-delivery.mjs';
import {foldDeliveredPanels} from '../src/panel-updates.mjs';
import {retireDeliveredReceipts} from '../src/receipt-history.mjs';
import {Advisory} from '../src/advisory.mjs';

test('fresh Planner switch defers only the duplicate stall alarm, exactly once',()=>{
  const scope='sha256:test', alarm={verdict:'stalled',reason:'repeated error',next_check:'compare inputs',evidence_ids:['E1','E2']};
  const advisory=new Advisory(null,{});
  advisory.monitor(alarm,{E1:{id:'E1',key:'a'},E2:{id:'E2',key:'b'}},scope);
  const row={source:'planner',revision:3,from:'D1',to:'D2',trigger:{kind:'monitor_stalled',evidence_ids:alarm.evidence_ids}};
  for(const change of [{source:'fallback_last_evaluation'},{to:'D1'},{trigger:{kind:'route_window'}},
      {trigger:{kind:'monitor_stalled',evidence_ids:['E1','E3']}}])
    assert.equal(advisory.deferToRoute({...row,...change},scope),false);
  assert.equal(advisory.deferToRoute(row,'sha256:different'),false);
  assert.equal(advisory.deferToRoute(row,scope),true);
  const restored=new Advisory(structuredClone(advisory.state),{});
  assert.equal(restored.deferToRoute({...row,revision:4},scope),false);
  assert.equal(restored.state.attempted.length,0);
  assert.equal(restored.state.pending.trigger,'semantic_stall');
  restored.markAttempt(restored.state.pending);
  assert.equal(restored.state.attempted.length,1);
  assert.equal(restored.state.pending,null);
  advisory.sync('sha256:changed');
  assert.equal(advisory.state.pending,null);
});

const base={
  semantic_planner:{enabled:true,phase:'solving',active_route:{id:'D3',executions:2,steps:['verify']},
    alternatives:[{id:'D2',status:'retained',hypothesis:'alternative'.repeat(100)}]},
  exploration:{active:false,negativeAnchors:[{id:'E7',command:'x'.repeat(1500)}],results:[{id:'XE2'}]},
  memories:[{kind:'blocker',id:'M1',condition:'unresolved'}],
  task:{goal:'public task'},evidence:[{id:'E9',stdout:'new data'}],
  completion:{gaps:[]},subgoals:{active:'G1'}
};
test('full decision fields stay accessible and hot states retain competing hypotheses',()=>{
  const entry={solverFlow:true,lastEvidencePanel:JSON.stringify(base)};
  const view=solverView(base);
  assert.ok(view.exploration.negativeAnchors[0].command.length<150);
  assert.deepEqual(view.memories,base.memories);
  assert.deepEqual(view.semantic_planner.active_route,base.semantic_planner.active_route);
  assert.deepEqual(view.completion,base.completion);
  for(const extra of [{monitor:{verdict:'stalled'}},{completion:{gaps:['recheck']}},{repair_focus:'file'},
    {semantic_planner:{...base.semantic_planner,pending:'route_window'}},{exploration:{...base.exploration,active:true}}]) {
    const full=solverView({...base,...extra});
    assert.deepEqual(full.semantic_planner.alternatives,base.semantic_planner.alternatives);
    assert.deepEqual(full.exploration.negativeAnchors,base.exploration.negativeAnchors);
  }
  const first=panelPage(entry,{section:'exploration',limit:90});
  const rest=panelPage(entry,{section:'exploration',offset:first.next_offset,revision:first.revision});
  assert.deepEqual(JSON.parse(first.text+rest.text),base.exploration);
  entry.lastEvidencePanel=JSON.stringify({...base,exploration:{active:true}});
  assert.throws(()=>panelPage(entry,{section:'exploration',offset:90,revision:first.revision}),/changed/);
  assert.throws(()=>panelPage(entry,{section:'__proto__'}),/Unknown/);
  assert.throws(()=>panelPage(entry,{section:'evidence'}),/Unknown/);
});
test('no early retirement on interrupted Solver and full anchor reissued after a cancelled step',()=>{
  const session=Session.create('flow-preserve');
  const entry={agent:{session},solverFlow:true,full:{state:{evidence:{}}}};
  const update=()=>evidenceMessage(entry,JSON.stringify(base),createUserMessage);
  const answer=interrupted=>session.append('assistant/message',{turn:1,step:1,stream:[],interrupted,
    message:createAssistantMessage({source:{provider:'mock',model:'local'},content:[{type:'text',text:'observed'}]})},
    {surfaceOp:'append'});
  session.append('user/message',update(),{surfaceOp:'append'});
  answer(true);
  retireDeliveredReceipts(entry);
  assert.equal(foldDeliveredPanels(entry),undefined);
  assert.match(session.deriveMessages()[0].content[1].text,/new data/);
  answer(false);
  retireDeliveredReceipts(entry);
  assert.equal(foldDeliveredPanels(entry).retired,1);
  const dropped=update();
  assert.equal(dropped.content.length,1);
  const replacement=update();
  assert.equal(replacement.source.summary,'Full KZ panel');
  assert.notEqual(replacement.id,dropped.id);
  assert.equal(replacement.content.length,1);
  assert.match(replacement.content[0].text,/D3/);
  assert.doesNotMatch(replacement.content[0].text,/new data/);
});
