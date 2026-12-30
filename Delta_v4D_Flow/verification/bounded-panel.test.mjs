import test from 'node:test';
import assert from 'node:assert/strict';
import {Session} from '@deepseek-ai/dsh-session';
import {createUserMessage, createAssistantMessage} from '@deepseek-ai/dsh-llm';
import {foldDeliveredPanels, panelChainVisible} from '../src/panel-updates.mjs';
import {evidenceMessage, projectEvidenceIndex} from '../src/evidence-delivery.mjs';
import {retireDeliveredReceipts} from '../src/receipt-history.mjs';
import {decodePanelDelta} from '../../HLD_v7_compact/verification/decode-panel-delta.mjs';

function fixture() {
  const session = Session.create('bounded-host');
  const entry = {agent:{session},full:{state:{evidence:{}}}};
  const messages = () => session.deriveMessages().filter(m=>m.source?.kind==='kz-state-update');
  const push = m => session.append('user/message',m,{surfaceOp:'append'});
  const answer = (step,interrupted=false) => session.append('assistant/message',
    {turn:1,step,message:createAssistantMessage({source:{provider:'mock',model:'mock'},
      content:[{type:'text',text:'inspected '+step}]}),stream:[],...(interrupted?{interrupted}:{})},
    {surfaceOp:'append'});
  const send = panel => {
    const m=evidenceMessage(entry,JSON.stringify(panel),createUserMessage);
    if (m) push(m);
    return m;
  };
  return {session,entry,messages,answer,push,send};
}
const panel = n => ({
  goal:'preserve this constraint '.repeat(55),
  evidence:[{id:'E'+n,stdout:'log '+n,exit:0}],
  semantic_planner:{active_route:{id:'D'+(n<4?1:2),executions:n},reason:n<4?'continue':'switch'},
  critic:{accepted:n>7},new_field:{a:'unseen',b:[1,n]}
});
function read(messages) {
  let state;
  for (const m of messages) {
    const raw=JSON.parse(m.content[0].text.split('\n')[1]);
    state=m.source.summary==='Full KZ panel'?raw:decodePanelDelta(state,raw);
  }
  return state;
}

test('DSH keeps a complete latest state and one fresh update through route and Critic changes',()=>{
  const {session,entry,send,answer,push,messages}=fixture();
  const task=createUserMessage({source:{kind:'user'},content:[{type:'text',text:'Current KZ panel. User task'}]});
  push(task);
  for(let i=1;i<=12;i++) {
    retireDeliveredReceipts(entry);
    const fold=foldDeliveredPanels(entry);
    if(i>=3) {
      assert.ok(fold.savedChars>0);
      assert.equal(messages().length,1);
      assert.deepEqual(read(messages()),projectEvidenceIndex(panel(i-1)));
      assert.equal(foldDeliveredPanels(entry),undefined);
    }
    const current=send(panel(i));
    assert.match(current.content[1].text,new RegExp('log '+i+'["]'));
    assert.deepEqual(read(messages()),projectEvidenceIndex(panel(i)));
    assert.ok(messages().length<=2);
    assert.ok(panelChainVisible(session,entry.panelChain.ids));
    assert.equal(send(panel(i)),null);
    answer(i);
  }
  assert.deepEqual(session.deriveMessages()[0],task);
  assert.equal(session.deriveMessages().filter(m=>m.role==='assistant').length,12);
  assert.ok(session.eventAt(1).data.content[1].text.includes('log 1'));
});

test('interruption, missing anchor and recovery preserve the unacknowledged receipt',()=>{
  const {session,entry,send,answer,messages}=fixture();
  send(panel(1)); answer(1); retireDeliveredReceipts(entry);
  send(panel(2)); answer(2,true); retireDeliveredReceipts(entry);
  const before=session.seq;
  assert.equal(foldDeliveredPanels(entry),undefined);
  assert.equal(session.seq,before);
  const seqs=session.surface.nodes.slice();
  const summary=createUserMessage({source:{kind:'summary'},content:[{type:'text',text:'Compacted'}]});
  session.append('user/message',summary,{sourceEventSeqs:seqs,
    surfaceOp:{op:'replace',startSeq:seqs[0],endSeq:seqs.at(-1)}});
  assert.equal(foldDeliveredPanels(entry),undefined);
  const recovered=send(panel(2));
  assert.equal(recovered.source.summary,'Full KZ panel');
  assert.match(recovered.content[1].text,/log 2/);
  assert.doesNotMatch(recovered.content[1].text,/log 1/);
  assert.deepEqual(read(messages()),projectEvidenceIndex(panel(2)));
});

test('unanswered delta, inherited prefix and a different chain are never overwritten',()=>{
  const {session,entry,send,answer}=fixture();
  const clean=n=>({...panel(n),evidence:[]});
  send(clean(1));answer(1);send(clean(2));answer(2,true);
  assert.equal(foldDeliveredPanels(entry),undefined);
  answer(3);
  const before=session.seq, chain=entry.panelChain;
  entry.panelChain={...chain,ids:['wrong',chain.ids.at(-1)]};
  assert.equal(foldDeliveredPanels(entry),undefined);
  entry.panelChain=chain;
  const child={agent:{session:{surface:session.surface,isOwnSeq:seq=>seq>0,
    eventAt:seq=>session.eventAt(seq),append:()=>assert.fail('must not replace inherited anchor')}},panelChain:chain};
  assert.equal(foldDeliveredPanels(child),undefined);
  assert.equal(session.seq,before);
});
