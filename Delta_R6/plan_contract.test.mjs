import assert from 'node:assert/strict';
import test from 'node:test';
import {existsSync, mkdtempSync, rmdirSync, rmSync, writeFileSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {r6AcceptPlan,r6ContractEnabled} from './plan_contract.mjs';

const root = existsSync(new URL('./frozen_delta/semantic-planner.mjs',import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {SemanticPlanner}=await import(root + 'semantic-planner.mjs');
process.env.HLD_PLANNER_PROTOCOL='3';

// The route texts are synthetic. Scores, evidence IDs and dispositions match
// the failing review. replay_contract.mjs exercises the original stored JSON.
function review() {
  const p=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,
    semanticRouteWindow:12,semanticMaxRoutes:12});
  const vote=(suitability,disposition='retain',evidence_ids=[]) =>
    ({suitability,disposition,reason:'probe the input boundary',evidence_ids});
  p.queue('initial');
  p.started(0);
  p.accept({task_model:{problem:'case',environment:'workspace',unknowns:[]},
    new_routes:['client','server'].map((target,i)=>({hypothesis:'error in '+target,
      mechanism:'inspect '+target,target,steps:['read','check'],progress_signal:'reproduction',
      abandon_when:'contradiction',evidence_ids:[],evaluation:vote(i?0.4:0.8)})),
    reason:'first plan',existing_evaluations:{}},{},0);
  const ids=['E7','E8','E9','E10'];
  const supplied=Object.fromEntries(ids.map(id=>[id,{id}]));
  p.queue('route_window',ids);
  p.state.pending.r6_anchor='E10';
  p.started(10);
  const answer={new_routes:[],existing_evaluations:{
    D1:vote(0.96,'retain',ids), D2:vote(0.25,'defer',['E7','E10'])},
    reason:'distinguish assumptions',evidence_ids:['E10']};
  const events=[];
  const apply=()=>r6AcceptPlan(p,answer,supplied,10,(event,data)=>events.push({event,...data}));
  return {p,supplied,answer,events,apply};
}

test('a deferred alternative is carried as history only and the active vote survives',()=>{
  const {p,supplied,answer,events,apply}=review();
  const before=structuredClone(answer);
  assert.throws(()=>p.accept(answer,supplied,10),/invalid route evaluation/);
  apply();
  assert.deepEqual(answer,before);
  assert.equal(p.state.revision,2);
  assert.equal(p.state.active,'D1');
  assert.equal(p.active().evaluation.assessment_source,'current_model');
  const old=p.state.routes.find(r=>r.id==='D2').evaluation;
  assert.equal(old.assessment_source,'carried_history');
  assert.equal(old.suitability,0.4);
  assert.deepEqual(events,[{event:'r6_plan_contract',anchor:'E10',status:'accepted',
    deferred:['D2'],to:'D1',revision:2}]);
});

test('a deferred alternative cannot win even with a higher score',()=>{
  const {answer,p,apply}=review();
  answer.existing_evaluations.D2.suitability=1;
  answer.existing_evaluations.D1.suitability=0.2;
  apply();
  assert.equal(p.state.active,'D1');
});

test('explicitly retained winner and changed macro axis can still switch',()=>{
  const {answer,p,apply,events}=review();
  answer.existing_evaluations.D2.disposition='retain';
  answer.existing_evaluations.D2.suitability=1;
  answer.contrast={dimension:'target',reason:'different input boundary'};
  apply();
  assert.equal(p.state.active,'D2');
  assert.deepEqual(events[0].deferred,[]);
});

test('unanchored periodic and native alarm paths opt out',()=>{
  const {p}=review();
  assert.equal(r6ContractEnabled(p.state),true);
  p.state.pending.kind='repeated_observation_loop';
  assert.equal(r6ContractEnabled(p.state),false);
  p.state.pending={kind:'route_window'};
  assert.equal(r6ContractEnabled(p.state),false);
});

test('malformed or unsupported decisions cannot mutate the registry or earn credit',()=>{
  for(const mutate of [
    (a,d)=>d.evidence_ids.push('E999'),
    (a,d)=>delete d.evidence_ids,
    (a,d)=>d.suitability=1.1,
    (a,d)=>d.reason='',
    (a,d)=>d.disposition='maybe',
    (a,d)=>a.existing_evaluations.D9=d,
    a=>a.selected_route_id='D2',
    a=>a.existing_evaluations.D1.disposition='defer',
    a=>delete a.existing_evaluations.D1,
    a=>a.evidence_ids=['E999'],
    a=>a.existing_evaluations.D1.evidence_ids=['E999'],
    (a,d)=>a.new_routes=[{evaluation:d}],
  ]){
    const {answer,p,events,apply}=review();
    mutate(answer,answer.existing_evaluations.D2);
    const before=structuredClone(p.state);
    assert.throws(apply);
    assert.equal(events.at(-1).status,'rejected');
    assert.deepEqual(p.state,before);
  }
});

test('offline acceptance CLI pairs requests to answers by session',()=>{
  const {answer,supplied,p}=review();
  const s=p.state;
  const payload={routes:s.routes,trigger:s.pending,active_route_id:s.active,
    task_model:s.taskModel,next_route_id:'D3',recent_evictions:[],route_window_capacity:12,
    evidence:supplied,control_events:{},known_evidence_ids:Object.keys(supplied)};
  const role='semantic_planner',sessionId='r6test';
  const rows=[{event:'r6_review_requested',revision:1},
    {role,sessionId,event:'role_request',payload},
    {role,sessionId:'other',event:'role_response',output:'invalid'},
    {role,sessionId,event:'role_response',output:JSON.stringify(answer)}];
  const dir=mkdtempSync(join(tmpdir(),'r6-review-test-')),path=join(dir,'audit.jsonl');
  try {
    writeFileSync(path,rows.map(row=>JSON.stringify(row)).join('\n'));
    const row=JSON.parse(execFileSync(process.execPath,
      [fileURLToPath(new URL('./replay_contract.mjs', import.meta.url)),path],{encoding:'utf8'}));
    assert.match(row.original,/invalid route evaluation/);
    assert.equal(row.status,'accepted');
    assert.equal(row.current_evaluation,true);
    assert.deepEqual(row.historical,['D2']);
  } finally {
    rmSync(path,{force:true});
    rmdirSync(dir);
  }
});
