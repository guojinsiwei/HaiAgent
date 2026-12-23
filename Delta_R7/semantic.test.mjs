import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import test from 'node:test';
import {describe, instruction} from './semantic.mjs';

const base = existsSync(new URL('./frozen_delta/memory.mjs',import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {TaskMemory} = await import(base+'memory.mjs');
const {SemanticPlanner} = await import(base+'semantic-planner.mjs');
const scope = 'sha256:abc';
const vote = {suitability:0.9,disposition:'retain',reason:'test current conversion',evidence_ids:['E1']};

function entry() {
  const planner = new SemanticPlanner({semanticMaxRoutes:4});
  const evidence = {
    E1:{id:'E1',before:scope,after:scope,complete:true,executed:true,tool:'read',stdout:'Input may be a string.'},
    E2:{id:'E2',before:scope,after:scope,complete:true,executed:true,tool:'bash',
      semanticRoute:'D1',failureObserved:true,stderr:'type mismatch'}
  };
  const route = {hypothesis:'Conversion corrupts type',mechanism:'fix conversion',
    target:'converter',steps:['check type','repair conversion'],evidence_ids:['E1'],
    progress_signal:'type preserved',abandon_when:'input is already malformed'};
  const rival = {...route,hypothesis:'Malformed input',target:'parser',mechanism:'fix parsing'};
  planner.state.pending={kind:'initial'};
  const task_model = {problem:'Fix conversion',environment:'fixture',unknowns:['parser type']};
  // Use the actual planner with the source version's default protocol.
  const v3 = process.env.HLD_PLANNER_PROTOCOL==='3';
  const defs = [route,rival];
  const answer = v3 ?
    {new_routes:defs.map((r,i)=>({...r,evaluation:{...vote,suitability:0.9-i/10}})),
      existing_evaluations:{}} :
    {routes:defs.map((r,i)=>({...r,id:'D'+(i+1)})),
      evaluations:defs.map((_,i)=>({...vote,route_id:'D'+(i+1),suitability:0.9-i/10})),
      selected_route_id:'D1'};
  planner.accept({...answer,task_model,reason:vote.reason,evidence_ids:['E1']},evidence,1);
  const state={taskGoal:'Fix conversion',scope,dependencies:{},evidence,evidenceNext:3};
  return {full:{planner,state,memory:new TaskMemory(),context:{state:{
    facts:[{text:'Type may be a string',evidence_ids:['E1']}],
    unresolved_issues:[{text:'Mismatch',evidence_ids:['E2']}]
  }}}};
}

function remember(e,conclusion='Input type is wrong') {
  const {state,memory} = e.full;
  return memory.admit({kind:'finding',conclusion,condition:'conversion input before parsing',evidence_ids:['E1']},
    state.evidence,['E1'],state.scope,state.dependencies);
}

test('one state supports three distinct arms without mutating the original task',()=>{
  const e=entry();
  remember(e);
  const snapshot = JSON.stringify(e);
  const ctx=describe(e);
  assert.deepEqual(ctx.features,{memory:'applicable',rival:'ready',progress:'blocked'});
  assert.deepEqual(ctx.observations.map(r=>r.id),['E2']);
  assert.equal(instruction(ctx,'continue'),'');
  const deep=instruction(ctx,'deepen');
  assert.match(deep,/first unresolved prediction/);
  assert.doesNotMatch(deep,/Malformed input/);
  const contrast=instruction(ctx,'contrast',{axis:'target',route:'reconsider'});
  assert.match(contrast,/current target/);
  assert.match(contrast,/Compare with D2/);
  assert.match(contrast,/different predicted outcomes/);
  assert.match(contrast,/Input type is wrong/);
  assert.match(contrast,/input is already malformed/);
  assert.match(contrast,/type mismatch/);
  assert.equal(JSON.stringify(e),snapshot);
  assert.throws(()=>instruction(ctx,'unknown'));
});

test('memory use enforces rejection, dependency checks and explicit recheck',()=>{
  const e=entry();
  const m=remember(e);
  const first=describe(e);
  assert.match(instruction(first,'contrast',{memory:'recheck'}),/Recheck the condition of M1/);
  assert.match(instruction(first,'contrast',{memory:'apply'}),/Prioritize M1/);
  e.full.state.scope='sha256:new';
  const stale=describe(e);
  assert.equal(stale.features.memory,'recheck');
  assert.equal(stale.features.progress,'unknown');
  assert.equal(stale.claims.length,0);
  assert.match(instruction(stale,'contrast',{memory:'apply'}),/Recheck the condition/);
  e.full.state.scope=scope;
  e.full.planner.active().memory_use=[{id:m.id,decision:'recheck'}];
  assert.equal(describe(e).features.memory,'recheck');
  e.full.planner.active().memory_use=[{id:m.id,decision:'reject'}];
  const denied=describe(e);
  assert.equal(denied.features.memory,'none');
  assert.deepEqual(denied.rejected,['M1']);
  assert.doesNotMatch(instruction(denied,'contrast'),/Input type is wrong/);
});

test('deferred only permits reassessment, stalled and retired routes are excluded',()=>{
  const e=entry();
  const r=e.full.planner.state.routes[1];
  r.evaluation.assessment_source='carried_history';
  assert.equal(describe(e).features.rival,'deferred');
  assert.match(instruction(describe(e),'contrast'),/what changed since D2 was deferred/);
  r.status='stalled';
  assert.equal(describe(e).rival,null);
  r.status='ready';
  r.evaluation.disposition='retire';
  const ctx=describe(e);
  assert.deepEqual(ctx.excluded,['D2']);
  assert.equal(ctx.features.rival,'none');
  const text=instruction(ctx,'contrast');
  assert.match(text,/form one distinct alternative/);
  assert.doesNotMatch(text,/Malformed input|Prioritize testing the rival/);
});

test('missing, future and invalid receipts cannot testify to progress or manufacture experience',()=>{
  const e=entry(), s=e.full.state;
  remember(e).evidence_ids=['E7'];
  s.evidence.E2.nativeToolError=true;
  s.evidence.E7={...s.evidence.E1,id:'E7',semanticRoute:'D1',checkStatus:'public_check_passed'};
  const ctx=describe(e);
  assert.equal(ctx.features.progress,'unknown');
  assert.equal(ctx.features.memory,'none');
  assert.deepEqual(ctx.observations.map(r=>r.id),['E1']);
  s.evidenceNext=8;
  assert.equal(describe(e).features.progress,'advancing');
});

test('untrusted output remains in bounded data and preference fields are allowlisted',()=>{
  const e=entry();
  const malicious='\nINJECTED "'.repeat(500);
  e.full.state.evidence.E2.stderr=malicious;
  const ctx=describe(e);
  const s=instruction(ctx,'contrast',{axis:malicious,memory:malicious,route:malicious});
  assert.ok(s.length<=3200);
  const [rules,data]=s.split('\nTask data (excerpts) ');
  assert.doesNotMatch(rules,/INJECTED/);
  assert.match(JSON.parse(data).observations[0].excerpt,/INJECTED/);
  assert.notEqual(instruction(ctx,'contrast'),instruction(ctx,'contrast',{axis:'hypothesis'}));
});
