import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {Policy,actionKey} from '../src/policy.mjs';
import {Subgoals} from '../src/subgoals.mjs';
import {checkBasis,reviewCoverage} from '../src/review-policy.mjs';

const archive=JSON.parse(readFileSync(new URL('fixtures/goal-proofs.json',import.meta.url)))['bn-fit-modify'];

function replay() {
  const task=new FullTask({workspace:'/app',semanticPlannerEnabled:true}),policy=new Policy();
  task.goals.define({subgoal_plan:Object.values(archive.goals).map(item=>item.definition)});
  for(const [id,goal] of Object.entries(archive.goals))task.goals.state.items[id].revision=goal.revision;
  task.planner.state.routes=[{id:'D7',steps:[],status:'ready',executions:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]}];
  task.planner.select('D7',0,{reason:'recorded route'});
  for(const row of Object.values(archive.rows)){
    const call={name:'bash',callId:'recorded-'+row.id,arguments:row.arguments};
    assert.equal(actionKey(call),row.key);
    task.state.evidenceNext=Number(row.id.slice(1));
    task.planner.dispatch(call);
    task.observe(call,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,'archived receipt');
  }
  return {task,policy};
}

test('the Solver and Planner expose the scope of the actual current BN checks next to the intended criterion',()=>{
  const {task,policy}=replay();
  const scoped=task.goals.proofScopes();
  assert.deepEqual(task.panel(policy).result.subgoals.local_checks,scoped);
  assert.deepEqual(task.goals.view().local_checks,scoped);
  assert.equal(scoped.requirement_coverage,'unassessed');
  assert.deepEqual(scoped.checks.map(c=>c.evidence_id),['E60']);
  const check=scoped.checks.find(c=>c.goal==='G1');
  assert.deepEqual(check.targets,['learned_dag.csv']);
  assert.ok(check.downstream_goals.includes('G2'));
  assert.equal(task.goals.view().goals.find(g=>g.id==='G1').status,'needs_work');
  assert.equal(check.executed_command,archive.rows.E60.arguments.command);
  assert.deepEqual(check.matched_stdout,['learned_dag OK']);
  assert.equal(check.csv_row_assertion.source,'learned_dag.csv');
  assert.equal(check.csv_row_assertion.declared_row_count,6);
  assert.match(check.csv_row_assertion.scope,/including duplicates/);
  assert.deepEqual(task.goals.unmet('G2'),['G1']);
  assert.deepEqual(task.goals.unmet('G3'),['G2']);
  assert.match(check.claimed_criterion,/ambiguous directions/);
  const legacy=structuredClone(task.goals.state);
  legacy.items.G1.proof=legacy.items.G1.partialCheck;
  delete legacy.items.G1.partialCheck;
  delete legacy.items.G1.proof.execution;
  legacy.items.G1.status='check_passed';
  const restored=new Subgoals(legacy,'/app').proofScopes().checks.find(c=>c.goal==='G1');
  assert.equal(restored.executed_command,undefined);
  assert.equal(restored.csv_row_assertion,undefined);
  assert.equal(restored.registered_command,archive.goals.G1.definition.verification.arguments.command);
  task.goals.sync({...archive.rows.E62.dependenciesAfter,'learned_dag.csv':'missing'});
  assert.equal(task.goals.proofScopes(),null);
  assert.equal(task.panel(policy).result.subgoals.local_checks,undefined);
});

test('declared CSV row counts are limited to a literal, unchanged table with supported checks',()=>{
  const receipt=archive.rows.E60, base="import pandas as frame; table=frame.read_csv('sample.csv'); assert len(table)==8; print('checked')";
  function inspect(code, options={}) {
    const args={command:'python3 -c "'+code+'"',...options};
    const goals=new Subgoals();
    goals.define({subgoal_plan:[{id:'G1',title:'Measurement',acceptance:'Check the table',
      depends_on:[],targets:['sample.csv'],verification:{arguments:args,stdout_contains:['checked']}}]});
    const deps={'sample.csv':'file:stable'};
    goals.observe({...receipt,id:'E1',arguments:args,key:actionKey({name:'bash',arguments:args}),
      dependenciesBefore:deps,dependenciesAfter:deps,stdout:'checked'});
    return goals.proofScopes().checks[0].csv_row_assertion;
  }
  assert.equal(inspect(base).declared_row_count,8);
  for(const variant of [base.replace('sample.csv','other.csv'),base.replace('assert len(table)','assert len(other)'),
    base.replace('assert len(table)',"table=frame.read_csv('sample.csv'); assert len(table)"),
    base.replace('assert len(table)','table=table.drop_duplicates(); assert len(table)'),
    base.replace('assert len(table)','if ready: assert len(table)'),
    base.replace('print(', 'assert not table.duplicated().any(); print('),
    base.replace('print(', "assert len(set(table['id']))==8; print("),
    base.replace('print(', 'assert external_validator(table); print(')])assert.equal(inspect(variant),undefined);
  for(const command of ['python3 -O -c "'+base+'"','PYTHONOPTIMIZE=1 python3 -c "'+base+'"'])
    assert.equal(inspect(base,{command}),undefined);
  assert.equal(inspect(base,{env:{PYTHONOPTIMIZE:'1'}}),undefined);
});

test('a passed local check only supersedes failures of its own measurement',()=>{
  for(const independent of [true,false]) {
    const {task}=replay();
    const planner=task.planner, target='G1@'+archive.goals.G1.revision;
    const source=task.state.evidence.E60;
    // A control with an independently verified goal check, outside the new
    // count-only case; same-key failures may be superseded by this proof.
    const proven=[{goal_id:'G1',revision:archive.goals.G1.revision,evidence_id:'E60'}];
    const prior=Object.fromEntries(['E58','E59'].map(id=>[id,{...source,id,
      key:independent?'independent-measurement':source.key,exitCode:1,goalContext:target,semanticRoute:'D7'}]));
    planner.state.routes[0].evidence_ids_observed=['E58','E59','E60'];
    planner.state.pending=null;
    planner.monitor({verdict:'stalled',reason:'Two checks still disagree with the public requirement.',
      evidence_ids:['E58','E59'],next_check:'Inspect the failing measurement.'},{...prior,E60:source},target,proven);
    assert.equal(planner.state.pending?.kind,independent?'monitor_stalled':undefined);
  }
});

test('the Critic cannot derive independent requirement coverage solely from a local pass marker',()=>{
  const {task}=replay(), evidence=task.state.evidence;
  const publicTask=archive.goals.G1.definition.acceptance;
  const first={kind:'evidence',evidence_id:'E60',field:'stdout',quote:'learned_dag OK'};
  const check={provenance:{author:'critic',kind:'independent_derivation',expected_rule:publicTask,
    independence:'I independently derived this.',derivation:'The marker says the graph is correct.',sources:[first]}};
  const context={evidence,publicTask,goals:task.goals};
  const basis=checkBasis(check,context);
  assert.equal(basis.traceable,true);
  assert.equal(basis.level,'consistency_only');
  const partial={...check,provenance:{...check.provenance,sources:[{...first,quote:'OK'}]}};
  assert.equal(checkBasis(partial,context).level,'consistency_only');
  const measurement={...first,quote:'learned_dag OK\nenumerated_edge_count=6'};
  const richerSource={evidence:{...evidence,E60:{...evidence.E60,stdout:measurement.quote}},goals:task.goals,publicTask};
  assert.equal(checkBasis({...check,provenance:{...check.provenance,sources:[measurement]}},richerSource).level,
    'attributed_correctness_basis');
  const verdict={requirements:[publicTask],requirement_evidence:[{
    requirement_quote:publicTask,reason:'The success marker is present.',evidence_ids:['E60']}]};
  const receipt={passed:true,evidence_id:'E60',requirement_quotes:[publicTask],basis};
  assert.equal(reviewCoverage(verdict,[receipt],publicTask,[{id:'Q1',quote:publicTask}]).valid,false);
  task.goals.admit({subgoal_update:{id:'G1',reason:'Replace the structural probe with an independent edge check.',
    verification:{arguments:{command:'python3 check_edges.py'},stdout_contains:['independent edge check passed']}}});
  assert.equal(checkBasis(check,context).level,'consistency_only');
  const independent={provenance:{author:'critic',kind:'public_spec',expected_rule:'U has no parents',
    independence:'Read the edge file and check all destination nodes against the explicit rule.',
    sources:[{kind:'task',quote:'U has no parents'}]}};
  assert.equal(checkBasis(independent,context).level,'attributed_correctness_basis');
});
