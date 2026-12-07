import test from 'node:test';
import assert from 'node:assert/strict';
const {CompletionLedger}=await import(process.env.KZ_COMPLETION_MODULE??'../../src/completion.mjs');
const row=(id,stdout)=>({id,key:'check.py',executed:true,exitCode:0,complete:true,stdout,stderr:''});
const state=()=>({scope:'sha256:stable',dependencies:{},evidence:{E1:row('E1','A')}});

test('completion notices a new intervening result even if the latest result returns to A',()=>{
  const ledger=new CompletionLedger(),s=state(),before=ledger.token(s);
  s.evidence.E2=row('E2','B: newly observed diagnostic');
  s.evidence.E3=row('E3','A');
  assert.notEqual(ledger.token(s),before,'A -> B -> A is not the same evidence set as A');
});
test('renumbering an identical receipt alone does not purchase another Critic review',()=>{
  const ledger=new CompletionLedger(),s=state(),before=ledger.token(s);
  s.evidence.E2=row('E2','A');assert.equal(ledger.token(s),before);
});
test('serialized restore preserves semantic evidence identity',()=>{
  const ledger=new CompletionLedger(),s=state();s.evidence.E2=row('E2','B');
  assert.equal(ledger.token(s),ledger.token(JSON.parse(JSON.stringify(s))));
});
test('an intervening complete failure remains review-relevant after a passing receipt',()=>{
  const ledger=new CompletionLedger(),s=state(),before=ledger.token(s);
  s.evidence.E2={...row('E2','A'),exitCode:1,stderr:'new failure'};
  s.evidence.E3=row('E3','A');assert.notEqual(ledger.token(s),before);
});
