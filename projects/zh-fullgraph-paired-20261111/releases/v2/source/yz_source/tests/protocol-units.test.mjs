import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {SUZController} from '../src/controller.mjs';
import {PROMPTS} from '../src/prompts.mjs';

test('reference errors identify field, invalid IDs and allowed IDs without changing acceptance',()=>{
  const c=new SUZController({taskId:'references',instruction:'Read the visible dimension'});
  c.state.supplied.planner={evidence_ids:['E2'],control_ids:[]};
  const before=c.snapshot();
  assert.doesNotThrow(()=>c.refs('planner',['E2']));
  for(const ids of [undefined,[],['E999'],['E2','E2'],['F2']]) {
    assert.throws(()=>c.refs('planner',ids,1,'diagnosis.alternatives[0].evidence_ids'),error=>{
      assert.match(error.message,/unknown or missing evidence IDs/);
      const data=JSON.parse(error.message.split('; ')[1]);
      assert.equal(data.field,'diagnosis.alternatives[0].evidence_ids');
      assert.deepEqual(data.allowed_ids,['E2']);
      assert.equal(data.minimum,1);return true;
    });
  }
  assert.deepEqual(c.snapshot(),before);
});

test('unit preservation and planner step-budget revision preserve Critic and other role prompts',()=>{
  assert.match(PROMPTS.converter,/Preserve visible units/);
  // Frozen baseline digests keep this test usable in a standalone release.
  const original={
    critic_check:'25679bc3426f38b2f4039d8d919f25620c561d489c0097cc1537bd86c341f117',
    critic_verify:'84c5a34f7cce0548e69584c2cc0dbfcbf4530b326e6108322d9b10590eb26cf7',
    critic_audit:'04daa141a1390eb5793a23128ea12ed16feb2ac247d3c98dff6f5caa3ace38d6',
    // Explicit protocol migration: count quota replaced by serialized text budget.
    planner:'395186b105f5b434bf0429e11318173d12b443f0d290209ea21277a6edc23935',
    monitor:'1f110e584ee937329599ed829a029cda9ff192fb381821a5a123fdd04c4d12ad',
    critic:'51d5899873c41422a99fd976124dd3c9965dbd8dd840a9bc0aae885f0d9f88d2'};
  for(const [key,digest] of Object.entries(original))
    assert.equal(createHash('sha256').update(PROMPTS[key]).digest('hex'),digest,key);
});
