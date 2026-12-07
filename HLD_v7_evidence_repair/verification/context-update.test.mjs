import assert from 'node:assert/strict';
import test from 'node:test';
import {createUserMessage} from '@deepseek-ai/dsh-llm';
import {joinContextSections} from '@deepseek-ai/dsh-system-prompt';
import {refreshPendingEvidence} from '../src/context-update.mjs';

function snapshot(panel) {
  const sections=[{name:'other:instructions',text:'preserve other context'},
    {name:'kz:evidence',text:panel}];
  return createUserMessage({content:[{type:'text',text:joinContextSections(sections)}],
    source:{kind:'runtime-context',form:'snapshot',sections}});
}

test('a pre-step review reaches the imminent Solver request in one host snapshot',()=>{
  const before=snapshot('old receipts');
  const user=createUserMessage({content:[{type:'text',text:'public task'}],source:{kind:'user'}});
  const next='{"monitor":{"next_check":"measure the actual output"}}';
  const result=refreshPendingEvidence([user,before], [user], next);
  assert.equal(result.changed,true);
  assert.equal(result.messages.length,2);
  assert.equal(result.messages[0],user);
  const updated=result.messages[1];
  assert.equal(updated.id,before.id);
  assert.equal(updated.source.sections[0],before.source.sections[0]);
  assert.equal(updated.source.sections[1].text,next);
  assert.equal(updated.content[0].text,joinContextSections(updated.source.sections));
  assert.ok(!updated.content[0].text.includes('old receipts'));
  assert.equal(before.source.sections[1].text,'old receipts');
  assert.equal(refreshPendingEvidence(result.messages,[user],next).changed,false);
});

test('fallback area is restricted to an uncommitted, unmodified snapshot owned by the host',()=>{
  const original=snapshot('old');
  assert.equal(refreshPendingEvidence([original],[original],'new'),null);
  assert.equal(refreshPendingEvidence([],[],'new'),null);
  assert.equal(refreshPendingEvidence([{...original,source:{...original.source,kind:'user'}}],[],'new'),null);
  assert.equal(refreshPendingEvidence([{...original,content:[{type:'text',text:'another hook added text'}]}],[],'new'),null);
});
