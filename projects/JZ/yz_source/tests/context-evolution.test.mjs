import {test} from 'node:test';
import assert from 'node:assert/strict';
import {ContextEvolution,validateContextEvolution,recordKey} from '../src/context-evolution.mjs';
import {solverContext,reserveMemories,contextLimits} from '../src/gui-context.mjs';
const config={schema_version:1,mode:'enforce',min_samples:2};
const memory=(id,extra={})=>({id,kind:'finding',conclusion:'Condition-bound observation '+id,condition:'ONLY when the original control is visible',evidence_ids:['E1'],targets:[],...extra});
function feed(learner,id,n,outcome='effective',extra={}) {
  const e='E'+n,controller={state:{step:n,recent:[e],events:[{type:'role_applied',role:'monitor',step:n}],evidence:{[e]:{complete:true,executed:true,receipt_status:'unknown',...extra}}},memory:{state:{items:[memory(id)]}}};
  return learner.observe(controller,{evidence_id:e,memory_use:[{id,decision:'apply'}],semantic_result:{evidence_id:e,outcome}});
}
const structured={facts:[{text:'old useful',evidence_ids:['E1'],frame_id:'F1'},{text:'old unrelated',evidence_ids:['E2'],frame_id:'F2'},
  {text:'latest before',evidence_ids:['E3'],frame_id:'F3'},{text:'current',evidence_ids:['E4'],frame_id:'F4'}],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]};
const input={role:'solver',memories:[memory('M1'),memory('M2',{evidence_ids:['E2']})],structured,currentFrame:'F4'};
test('minimum independent samples, dedup, bounded adaptive score and unknown/failure exclusion',()=>{
  const x=new ContextEvolution('T',config);
  assert.equal(feed(x,'M1',1).revision,1);assert.equal(x.score('M1'),0);
  assert.equal(feed(x,'M1',1),null);assert.equal(x.state.revision,1);
  assert.equal(feed(x,'M1',2,'uncertain'),null);
  assert.equal(feed(x,'M1',2,'effective',{receipt_status:'failure'}),null);
  feed(x,'M1',2);assert.equal(x.score('M1'),1);
  for(let i=3;i<13;i++)feed(x,'M1',i,'ineffective');
  assert.equal(x.score('M1'),-1);assert.equal(x.state.memories.M1.length,8);
  assert.equal(x.state.seen.length,12);assert.ok(x.state.updates.every(u=>u.causal_benefit_proven===false));
});
test('no accepted Monitor transaction means no training even with apparent effective signal',()=>{
  const x=new ContextEvolution('T',config),controller={state:{step:1,recent:['E1'],events:[],evidence:{E1:{complete:true,executed:true,receipt_status:'unknown'}}},memory:{state:{items:[memory('M1')]}}};
  assert.equal(x.observe(controller,{evidence_id:'E1',memory_use:[{id:'M1',decision:'apply'}],semantic_result:{evidence_id:'E1',outcome:'effective'}}),null);
  assert.equal(x.state.revision,0);
});
test('presentation is pure, reorders whole records, and keeps pinned/disputed positions',()=>{
  const x=new ContextEvolution('T',config);feed(x,'M1',1,'ineffective');feed(x,'M1',2,'ineffective');
  const before=x.snapshot(),saved=structuredClone(input),out=x.present(input);
  assert.deepEqual(out.memories.map(m=>m.id),['M2','M1']);assert.deepEqual(out.memories[1],input.memories[0]);
  assert.deepEqual(x.snapshot(),before);assert.deepEqual(input,saved);
  assert.deepEqual(x.present({...input,pinnedIds:['M1']}).memories,input.memories);
  assert.deepEqual(x.present({...input,memories:[memory('M1',{disputed:{reason:'new contrary evidence'}}),memory('M2')]}).memories.map(m=>m.id),['M1','M2']);
});
test('untrained and unrelated learned memories leave presentation and trimming policy unchanged',()=>{
  const x=new ContextEvolution('T',config),a=x.present(input);
  assert.deepEqual(a.memories,input.memories);assert.deepEqual(a.structured,input.structured);
  assert.ok(Object.values(a.protectedStructured).every(v=>v.length===0));
  feed(x,'M9',1);feed(x,'M9',2);
  const b=x.present(input);assert.deepEqual(b.structured,input.structured);assert.ok(Object.values(b.protectedStructured).every(v=>v.length===0));
});
test('learned information priority keeps high-value earlier history behind unassociated history and protects recent/current records',()=>{
  const x=new ContextEvolution('T',config);feed(x,'M1',1);feed(x,'M1',2);
  const out=x.present(input);
  assert.deepEqual(out.structured.facts.map(f=>f.text),['old unrelated','old useful','latest before','current']);
  assert.ok(out.protectedStructured.facts.includes(recordKey(structured.facts[3])));
  assert.ok(out.protectedStructured.facts.includes(recordKey(structured.facts[2])));
  const payload={original_task:'x'.repeat(14000),obligations:[],planner:{},visual:{transitions:[]},memory:[],evidence:{},feedback:[]};
  const result=solverContext(payload,out.structured,reserveMemories([],8000),contextLimits({maxChars:12000,memoryChars:8000}),out.protectedStructured);
  assert.deepEqual(result.structured_context.facts.map(f=>f.text),['latest before','current']);
  assert.equal(result.context_management.soft_overflow,true);
});
test('shadow learns and diagnoses while displaying native presentation',()=>{
  const x=new ContextEvolution('T',{...config,mode:'shadow'});feed(x,'M1',1,'ineffective');feed(x,'M1',2,'ineffective');
  const out=x.present(input);assert.deepEqual(out.memories,input.memories);assert.deepEqual(out.structured,input.structured);assert.deepEqual(out.protectedStructured,{});
  assert.deepEqual(out.decision.candidate_memory_ids,['M2','M1']);
});
test('budget pruning retains supplied evidence for protected information without adding archive-only IDs',()=>{
  const fact={text:'Current interpretation must retain supplied source',frame_id:'F1',evidence_ids:['E1','E99']};
  const context={facts:[fact],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]};
  const payload={original_task:'Exact task '.repeat(1800),obligations:[],planner:{},visual:{transitions:[]},memory:[],
    evidence:{E1:{id:'E1',frame_ids:['F0','F1']},E2:{id:'E2',frame_ids:['F1','F2']},E3:{id:'E3',frame_ids:['F2','F3']}},feedback:[]};
  const before=structuredClone({payload,context}),limits=contextLimits({maxChars:12000,memoryChars:8000});
  const selection=reserveMemories([],8000);
  const baseline=solverContext(payload,context,selection,limits);
  assert.equal(baseline.evidence.E1,undefined);assert.equal(baseline.structured_context.facts.length,0);
  const result=solverContext(payload,context,selection,limits,{facts:[recordKey(fact)]});
  assert.deepEqual(result.structured_context.facts,[fact]);assert.deepEqual(result.evidence.E1,payload.evidence.E1);
  assert.equal(result.evidence.E2,undefined);assert.deepEqual(result.evidence.E3,payload.evidence.E3);
  assert.equal(result.evidence.E99,undefined);assert.equal(result.context_management.soft_overflow,true);
  assert.deepEqual({payload,context},before);
});
test('checkpoints restore learned policy and reject malformed, cross-task and mismatched mode state',()=>{
  const x=new ContextEvolution('T',config);feed(x,'M1',1);feed(x,'M1',2);
  assert.deepEqual(new ContextEvolution('T',config,x.snapshot()).snapshot(),x.snapshot());
  assert.throws(()=>new ContextEvolution('OTHER',config,x.snapshot()),/cross-task/);
  assert.throws(()=>new ContextEvolution('T',{...config,mode:'shadow'},x.snapshot()),/configuration mismatch/);
  for(const invalid of [{...x.snapshot(),extra:true},{...x.snapshot(),revision:-1},{...x.snapshot(),seen:['E1','E1']},{...x.snapshot(),memories:{M1:[{evidence_id:'E0',outcome:'effective'}]}}])assert.throws(()=>new ContextEvolution('T',config,invalid));
  const duplicate=x.snapshot();duplicate.updates[1].evidence_id='E1';assert.throws(()=>new ContextEvolution('T',config,duplicate),/ledger/);
  const falsified=x.snapshot();falsified.memories.M1[0].outcome='ineffective';assert.throws(()=>new ContextEvolution('T',config,falsified),/differs/);
  assert.throws(()=>validateContextEvolution({...config,min_samples:1}));assert.throws(()=>validateContextEvolution({...config,unknown:true}));
  assert.deepEqual(validateContextEvolution({schema_version:1}),{schema_version:1,mode:'shadow',min_samples:2});
});
