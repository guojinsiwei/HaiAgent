import {test} from 'node:test';
import assert from 'node:assert/strict';
import {auditForkRecords,auditWholeTaskProof} from '../evolution/fork-selection.mjs';

const blocked='blocked_operation',reads='repeated_route_reads';

function fork(task,reason,{base=0,after=1,baseTokens=100,tokens=100}={}) {
  const fixed={action:'continue',reason:'native_window'};
  const decisions={fixed,early:{action:'review',reason},late:fixed};
  return {task,decisions:{continue:decisions,review:decisions},sources:{
    continue:{reward:base,tokens:baseTokens},review:{reward:after,tokens}}};
}

test('a single rescue or gains from only one branch keep the two-branch policy fixed',()=>{
  const first=fork('one',reads);
  const audit=auditForkRecords([first]);
  assert.equal(audit.selected,'fixed');
  assert.deepEqual(audit.promotionAudit.candidates.early.triggers[reads].unsupportedAfterOmitting,['one']);
  assert.deepEqual(audit.promotionAudit.candidates.early.triggers[blocked].isolatedTasks,[]);
  assert.equal(auditForkRecords([first,fork('two',reads)]).selected,'fixed');
  assert.throws(()=>auditForkRecords([first,first]),/Repeated development task/);
});

test('both covered branches must retain an advantage when any single supporting task is omitted',()=>{
  const records=[fork('one',reads),fork('two',reads),fork('three',blocked),fork('four',blocked)];
  assert.equal(auditForkRecords(records).selected,'early');
  records[3]=fork('four',blocked,{base:1,after:1,tokens:200});
  assert.equal(auditForkRecords(records).selected,'fixed');
  // A cheaper failure on a previously solved task vetoes the whole policy.
  records[3]=fork('four',blocked,{base:1,after:0,tokens:1});
  assert.equal(auditForkRecords(records).selected,'fixed');
});

test('whole-task measurement excludes mixed and unchanged traces from trigger-specific benefit',()=>{
  const row=(task,arm,reasons,tokens)=>({task,arm,executedReasons:reasons,executedChanges:reasons.length,reward:1,tokens});
  const proof=[];
  for(const [id,reasons] of [['a',[reads]],['b',[reads]],['c',[blocked]],['d',[reads,blocked]],['e',[]]]) {
    proof.push(row(id,'fixed',[],100),row(id,'early',reasons,80),row(id,'late',[],100));
  }
  const audit=auditWholeTaskProof(proof);
  assert.equal(audit.selected,'fixed');
  assert.deepEqual(audit.promotionAudit.candidates.early.triggers[blocked].isolatedTasks,['c']);
  proof.push(row('f','fixed',[],100),row('f','early',[blocked],90),row('f','late',[],100));
  assert.equal(auditWholeTaskProof(proof).selected,'early');
  assert.throws(()=>auditWholeTaskProof([...proof,proof[0]]),/Repeated development arm/);
  assert.throws(()=>auditWholeTaskProof(proof.slice(1)),/Invalid outcome/);
  assert.throws(()=>auditWholeTaskProof([{...proof[0],executedChanges:1}]),/Incomplete/);
});
