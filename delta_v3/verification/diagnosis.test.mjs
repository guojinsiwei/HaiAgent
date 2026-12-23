import {test} from 'node:test';
import assert from 'node:assert/strict';
import {Advisory} from '../src/advisory.mjs';
import {diagnosis, needsDiagnosis, plannerAlert} from '../src/planner-diagnosis.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';

const ctx = {evidence:{E1:{complete:true},E2:{complete:false}},control_events:{R1:{executed:false}}};
const route = {hypothesis:'H',steps:['read a public requirement'],abandon_when:'refuting result'};
const good = {verdict:'stalled',hypothesis:'H',check:'compare public outputs',difference:'test default',evidence_ids:['E1']};
test('invalid evidence, control-only claims and malformed diagnoses cannot become observations',()=>{
  assert.equal(diagnosis(good,route,ctx).origin,'explicit');
  for(const evidence_ids of [['E1','E1'],['E999'],['R1'],['E2'],[],['__proto__'],null]){
    const result = diagnosis({...good,evidence_ids},route,ctx);
    assert.equal(result.origin,'fallback');
    assert.equal(result.verdict,'unknown');
    assert.deepEqual(result.evidence_ids,[]);
  }
  assert.equal(diagnosis(undefined,route,ctx).check,route.steps[0]);
});
test('window reasons and alarm scope distinguish a blocked review from a normal one',()=>{
  assert.equal(needsDiagnosis({kind:'route_window',reason:'repeated_failure'}),true);
  assert.equal(needsDiagnosis({kind:'route_window',reason:'route_condition_refuted'}),true);
  assert.equal(needsDiagnosis({kind:'route_window',reason:'route_measurement_pending'}),false);
  const planner = new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticPlannerCooldown:4});
  planner.state.active='D1';
  planner.state.routes=[{id:'D1'}];
  const advisory=new Advisory();
  const rows=[{id:'E1',key:'A',rawHashes:{}}];
  const state={scope:'sha256:old'};
  advisory.queue('repeated_failure','Why?',rows,state.scope);
  planner.state.lastAttemptClock=8;
  assert.ok(plannerAlert(planner,advisory,state,10));
  assert.equal(planner.state.pending,null);
  assert.equal(plannerAlert(planner,advisory,{scope:'sha256:new'},14),null);
  assert.equal(planner.state.pending,null);
  advisory.queue('repeated_failure','Why?',rows,'sha256:new');
  const alarm=plannerAlert(planner,advisory,{scope:'sha256:new'},14);
  assert.equal(planner.state.pending.alertOnly,true);
  advisory.markAttempt(alarm);
  advisory.queue('repeated_failure','Why?',rows,'sha256:new');
  assert.equal(advisory.state.pending,null);
});
