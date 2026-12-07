import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration} from '../src/policy.mjs';

const withV3=fn=>{
  const old=process.env.HLD_PLANNER_PROTOCOL;process.env.HLD_PLANNER_PROTOCOL='3';
  try{return fn();}finally{if(old===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=old;}
};
const config=()=>configuration({semanticPlannerEnabled:true});
const evalFor=(suitability)=>({suitability,disposition:'retain',reason:'Current supplied observation supports this direction',evidence_ids:['E1']});
const definition=(hypothesis,mechanism)=>({hypothesis,mechanism,target:'public output',steps:['inspect changed premise','implement and verify'],progress_signal:'new checked artifact',abandon_when:'new observation contradicts premise',evidence_ids:['E1']});
function retained() {
  const p=new SemanticPlanner(config());
  p.state.routes=[{...definition('old premise','old method'),id:'D1',status:'active',executions:3,reviewed_at:0,evidence_ids_observed:['E1'],evaluation:evalFor(.2)},
    {...definition('alternative premise','alternative method'),id:'D2',status:'ready',executions:0,reviewed_at:0,evidence_ids_observed:[],evaluation:evalFor(.3)}];
  p.state.active='D1';p.state.phase='solving';p.state.nextRouteId=3;p.state.pending={kind:'repeated_observation_loop',evidence_ids:['E1']};
  return p;
}
const envelope=new_routes=>({new_routes,existing_evaluations:{D1:evalFor(.2)},reason:'Use the retained alternative on current observations',evidence_ids:['E1'],contrast:{dimension:'mechanism',reason:'Change the method and inspect a new premise'},memory_use:[]});

test('V3 actual first db-WAL response identifies both missing abandon_when fields; repaired raw JSON accepts atomically',()=>withV3(()=>{
  const corpus=new URL('../verification/recent-trajectory-audit-20261202/corpus/',import.meta.url);
  const m=JSON.parse(readFileSync(new URL('manifest.json',corpus)));
  const t=m.trials.find(t=>t.kind==='jobs'&&t.task==='db-wal-recovery'&&t.campaign.includes('paired5')&&t.row.arm==='hld-new');
  const es=t.event_files.flatMap(f=>readFileSync(new URL(f,corpus),'utf8').trim().split('\n').map(JSON.parse));
  const request=es.find(e=>e.event==='role_request'&&e.role==='semantic_planner');
  const response=es.find(e=>e.event==='role_response'&&e.role==='semantic_planner');
  const raw=JSON.parse(response.output),p=new SemanticPlanner(config()),before=JSON.stringify(p.state);
  assert.equal(raw.new_routes.length,2);assert.equal(raw.new_routes[0].abandon_when,undefined);
  assert.throws(()=>p.accept(raw,request.payload.evidence,1),/planner\.routes\[0\]\.abandon_when/);
  assert.equal(JSON.stringify(p.state),before);
  const fixed=structuredClone(raw);fixed.new_routes[0].abandon_when='Header observations refute structural corruption as the cause';
  assert.throws(()=>p.accept(fixed,request.payload.evidence,2),/planner\.routes\[1\]\.abandon_when/);
  assert.equal(JSON.stringify(p.state),before);
  fixed.new_routes[1].abandon_when='Frame observations show no recoverable committed page images';
  p.accept(fixed,request.payload.evidence,3);assert.equal(p.state.active,'D1');assert.equal(p.state.routes.length,2);
  assert.equal(raw.new_routes[0].abandon_when,undefined,'original trajectory is not mutated');
}));

test('V3 raw duplicate new_routes becomes current retained-route evaluation without generating another route',()=>withV3(()=>{
  const p=retained(),oldDefinition=structuredClone(p.state.routes[1]);
  const raw=envelope([{...definition(oldDefinition.hypothesis,oldDefinition.mechanism),evaluation:evalFor(.9)}]);
  p.accept(raw,{E1:{}},4);
  assert.equal(p.state.active,'D2');assert.equal(p.state.routes.length,2);assert.equal(p.state.nextRouteId,3);assert.equal(p.state.totalGenerated,0);
  const selected=p.state.routes.find(r=>r.id==='D2');assert.equal(selected.evaluation.suitability,.9);
  assert.deepEqual(selected.steps,oldDefinition.steps);assert.equal(selected.mechanism,oldDefinition.mechanism);
}));

test('V3 raw duplicate active route cannot disguise selecting a stalled route',()=>withV3(()=>{
  const p=retained(),before=JSON.stringify(p.state);
  const raw=envelope([{...definition('old premise','old method'),evaluation:evalFor(.9)}]);
  raw.existing_evaluations={D2:evalFor(.1)};
  assert.throws(()=>p.accept(raw,{E1:{}},4),/stagnation needs a different macro route/);
  assert.equal(JSON.stringify(p.state),before);
}));

test('V3 raw unknown citations on routes and evaluations remain rejected before duplicate coalescing',()=>withV3(()=>{
  for(const location of ['route','evaluation','top']) {
    const p=retained(),before=JSON.stringify(p.state);
    const raw=envelope([{...definition('alternative premise','alternative method'),evaluation:evalFor(.9)}]);
    if(location==='route')raw.new_routes[0].evidence_ids=['E999'];
    if(location==='evaluation')raw.new_routes[0].evaluation.evidence_ids=['E999'];
    if(location==='top')raw.evidence_ids=['E999'];
    assert.throws(()=>p.accept(raw,{E1:{}},4),/evidence_ids/);assert.equal(JSON.stringify(p.state),before);
  }
}));
