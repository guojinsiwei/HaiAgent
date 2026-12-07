import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {Subgoals,publicDeclaredEntityCount} from '../src/subgoals.mjs';
import {CompletionLedger} from '../src/completion.mjs';
import {actionKey} from '../src/policy.mjs';

const archive=JSON.parse(readFileSync(new URL('./fixtures/goal-proofs.json',import.meta.url)))['bn-fit-modify'];
const def=archive.goals.G1.definition;
const row=archive.rows.E60;
const deps=row.dependenciesAfter;
const fp=deps['learned_dag.csv'];
function replay(acceptance=def.acceptance, workspace='/app') {
  const g=new Subgoals(undefined,workspace);
  g.define({subgoal_plan:[{...def,acceptance},archive.goals.G2.definition]});
  const checks=g.observe({...row,clean:true});
  return {g,checks,request:g.pendingCountMeasurements()[0]};
}
const measurement=distinct_records=>({kind:'csv_record_counts',source:'learned_dag.csv',fingerprint:fp,
  columns:['to','from'],rows:6,distinct_records});

test('a pending compound condition exposes the complete small artifact tuples in measured column order',()=>{
  const values=Array.from({length:6},(_,i)=>['child '+i,'parent']);
  const {g,request}=replay();
  const original=structuredClone(values);
  assert.equal(g.applyCountMeasurement(request,{...measurement(6),distinct_record_values:values},deps),true);
  const result=g.view().count_obligations[0];
  assert.deepEqual(result.columns,['to','from']);
  assert.deepEqual(result.distinct_record_values,original);
  assert.match(result.next_check,/observed artifact data.*tool call.*remaining condition.*independent/iu);
  values[0][0]='changed after measurement';result.distinct_record_values[1][0]='changed in view';
  assert.deepEqual(g.countObligations()[0].distinct_record_values,original);
  assert.deepEqual(g.unmet('G2'),['G1']);
  const restored=new Subgoals(structuredClone(g.state),'/app');
  assert.equal(Object.hasOwn(restored.countObligations()[0],'distinct_record_values'),false);
  for(const [acceptance,measured] of [[def.acceptance,{...measurement(1),distinct_record_values:[original[0]]}],
    ['contains six nodes',{...measurement(6),distinct_record_values:original}],
    ['exactly six distinct rows',{...measurement(6),distinct_record_values:original}]]) {
    const {g,request}=replay(acceptance),control=replay(acceptance);
    assert.equal(g.applyCountMeasurement(request,measured,deps),true);
    assert.equal(control.g.applyCountMeasurement(control.request,{...measured,distinct_record_values:undefined},deps),true);
    assert.deepEqual(g.countObligations(),control.g.countObligations());
    assert.equal(Object.hasOwn(g.countObligations()[0],'distinct_record_values'),false);
  }
});

test('oversize or malformed tuple lists preserve the count without publishing partial data',()=>{
  const values=Array.from({length:6},(_,i)=>['child '+i,'parent']);
  const oversized=values.map((_,i)=>[String(i).repeat(40),'X'.repeat(40)]);
  for(const entries of [null,{},Array(6),values.slice(1),Array(6).fill(values[0]),[...values.slice(1),['x']],
    [...values.slice(1),[{},'y']],[...values.slice(1),['x\ny','z']],oversized]) {
    const {g,request}=replay();
    assert.equal(g.applyCountMeasurement(request,{...measurement(6),distinct_record_values:entries},deps),true);
    const observed=g.countObligations()[0];
    assert.equal(observed.status,'confirmed');assert.equal(Object.hasOwn(observed,'distinct_record_values'),false);
    assert.match(observed.next_check,/Select one remaining condition/u);
  }
  const args={...def.verification.arguments,command:def.verification.arguments.command.replace('len(d)==6','len(d)==9')};
  const g=new Subgoals(undefined,'/app');
  g.define({subgoal_plan:[{...def,acceptance:def.acceptance.replace('six','nine'),verification:{...def.verification,arguments:args}}]});
  g.observe({...row,arguments:args,command:args.command,key:actionKey({name:'bash',arguments:args})});
  const request=g.pendingCountMeasurements()[0];
  assert.equal(g.applyCountMeasurement(request,{...measurement(9),rows:9,
    distinct_record_values:Array.from({length:9},(_,i)=>[String(i),'p'])},deps),true);
  assert.equal(g.countObligations()[0].status,'confirmed');
  assert.equal(Object.hasOwn(g.countObligations()[0],'distinct_record_values'),false);
});

test('the real E60 footprint holds the dependency and separates its passed checker from evidence of six edges',()=>{
  for(const [m,status] of [[null,'unavailable'],[measurement(1),'contradicted'],[measurement(6),'confirmed']]) {
    const {g,checks,request}=replay();
    assert.equal(checks[0].passed,false);
    assert.equal(checks[0].local_check_passed,true);
    assert.equal(request.evidence_id,'E60');
    assert.equal(request.fingerprint,fp);
    assert.deepEqual(g.currentProofs(),[]);
    assert.equal(g.applyCountMeasurement(request,m,deps),true);
    assert.equal(g.countObligations()[0].status,status);
    assert.deepEqual(g.pendingCountMeasurements(),[]);
    assert.deepEqual(g.unmet('G2'),['G1']);
    assert.deepEqual(g.view().ready,['G1']);
    assert.equal(g.view().count_obligations[0].remaining_criterion,def.acceptance);
    assert.equal(new CompletionLedger().deterministicCoverage([{id:'count',goalIds:['G1']}],g),false);
    assert.equal(g.bindVerification({subgoal_id:'G1',revision:1,evidence_id:row.id},{E60:row},deps).passed,false);
    assert.equal(g.countObligations()[0].status,status);
    g.sync({...deps,'learned_dag.csv':'missing'});
    assert.deepEqual(g.countObligations(),[]);
    assert.equal(g.applyCountMeasurement(request,m,deps),false);
  }
});

test('separate fallback for pure row count, unique full records, and incompatible entity keys',()=>{
  for(const acceptance of ['contains 6 rows','contains six samples','contains six rows plus two keys']){
    const {g,request}=replay(acceptance);
    assert.equal(request,undefined);
    assert.equal(g.currentProofs().length,1);
  }
  const {g,request}=replay('The table must have exactly six distinct rows.');
  assert.equal(g.applyCountMeasurement(request,measurement(6),deps),true);
  assert.equal(g.currentProofs().length,1);
  assert.deepEqual(g.unmet('G2'),[]);
  for(const [acceptance,m] of [
    ['contains six nodes',measurement(1)],
    [def.acceptance,{...measurement(6),columns:['from','to','weight']}],
    [def.acceptance,{...measurement(6),rows:7}]
  ]) {
    const {g,request}=replay(acceptance);
    assert.equal(g.applyCountMeasurement(request,m,deps),true);
    assert.equal(g.countObligations()[0].status,'unavailable');
    assert.equal(g.countObligations()[0].rows,m.rows);
    assert.deepEqual(g.currentProofs(),[]);
  }
  assert.equal(publicDeclaredEntityCount('There are six total edges in the DAG.',6,'edges'),true);
  assert.equal(publicDeclaredEntityCount('Do not add 6 edges.',6,'edges'),false);
  assert.equal(publicDeclaredEntityCount('There are at least 6 edges.',6,'edges'),false);
  for(const workspace of ['/tmp','/app/other']) {
    const {g}=replay(def.acceptance,workspace);
    assert.equal(g.countObligations()[0].status,'unavailable');
    assert.deepEqual(g.pendingCountMeasurements(),[]);
  }
});

test('only a current keyed receipt can update a check, and restore remeasures the file',()=>{
  const {g,request}=replay(),m=measurement(6);
  for(const bad of [{...m,kind:'model_proposal'},{...m,source:'else.csv'},{...m,fingerprint:'file:old'},
    {...m,rows:6,distinct_records:7},{...m,columns:['from','from']}]) {
    assert.equal(g.applyCountMeasurement(request,bad,deps),false);
  }
  assert.equal(g.applyCountMeasurement(request,m,{...deps,'learned_dag.csv':'missing'}),false);
  assert.equal(g.applyCountMeasurement(request,m,deps),true);
  const restored=new Subgoals(structuredClone(g.state),'/app');
  assert.equal(restored.countObligations()[0].status,'unverified');
  assert.equal(restored.countObligations()[0].rows,undefined);
  const old=structuredClone(g.state);
  old.items.G1.proof=old.items.G1.partialCheck; delete old.items.G1.partialCheck;
  delete old.items.G1.proof.count; old.items.G1.status='check_passed';
  old.items.G2.status='check_passed';old.items.G2.proof={evidence:'E61',revision:1};
  const migrated=new Subgoals(old,'/app');
  assert.deepEqual(migrated.currentProofs(),[]);
  assert.equal(migrated.state.items.G2.status,'needs_recheck');
  g.admit({subgoal_update:{id:'G1',reason:'Verify the remaining conditions.',
    verification:{arguments:{command:'python independent.py'},stdout_contains:['verified']}}});
  assert.equal(g.applyCountMeasurement(request,m,deps),false);
  assert.deepEqual(g.countObligations(),[]);
  const args={command:'python independent.py'};
  g.observe({...row,id:'E63',stdout:'verified',command:args.command,arguments:args,key:actionKey({name:'bash',arguments:args})});
  assert.equal(g.currentProofs()[0].revision,2);
  assert.deepEqual(g.unmet('G2'),[]);
});

test('revising a checker cannot erase a counterexample on the unchanged artifact',()=>{
  const {g,request}=replay(),m=measurement(1);
  g.applyCountMeasurement(request,m,deps);
  const args={command:'python independent.py'};
  g.admit({subgoal_update:{id:'G1',reason:'Check with another script.',
    verification:{arguments:args,stdout_contains:['verified']}}});
  const nextRow={...row,id:'E63',stdout:'verified',command:args.command,arguments:args,key:actionKey({name:'bash',arguments:args})};
  g.observe(nextRow);
  assert.equal(g.countObligations()[0].status,'contradicted');
  assert.equal(g.countObligations()[0].measured_goal_revision,1);
  assert.deepEqual(g.currentProofs(),[]);
  const restored=new Subgoals(structuredClone(g.state),'/app'),pending=restored.pendingCountMeasurements()[0];
  assert.equal(pending.revision,2);
  assert.equal(restored.applyCountMeasurement(request,m,deps),false);
  assert.equal(restored.applyCountMeasurement(pending,m,deps),true);
  assert.equal(restored.countObligations()[0].status,'contradicted');
  const updated={...deps,'learned_dag.csv':'file:'+'a'.repeat(64)};
  restored.sync(updated);
  assert.deepEqual(restored.countObligations(),[]);
  restored.observe({...nextRow,id:'E65',dependenciesBefore:updated,dependenciesAfter:updated});
  assert.equal(restored.currentProofs()[0].revision,2);
});
