import assert from 'node:assert/strict';
import test from 'node:test';
import {SemanticPlanner} from '../src/semantic-planner.mjs';

const route=score=>({hypothesis:'test the original entry point',mechanism:'compare the emitted result',target:'public program',
  steps:['run the smallest example','check the actual output'],progress_signal:'matched output',abandon_when:'mismatched output',
  evidence_ids:['E1'],evaluation:{suitability:score,disposition:'retain',reason:'distinguish the two interpretations',evidence_ids:['E1']}});
const answer=(first,second)=>({task_model:{problem:'resolve output',environment:'public CLI',unknowns:[]},
  new_routes:[first,second],existing_evaluations:{},reason:'test the observed divergence',evidence_ids:['E1']});

test('a redundant lower-ranked alternate cannot discard an otherwise valid plan',t=>{
  const previous=process.env.HLD_PLANNER_PROTOCOL;process.env.HLD_PLANNER_PROTOCOL='3';
  t.after(()=>{if(previous===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=previous;});
  const planner=()=>new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,semanticMaxRoutes:3});
  const ok=planner();
  ok.accept(answer(route(.9),route(.4)),{E1:{}},0);
  assert.equal(ok.state.totalGenerated,1);
  assert.ok(ok.drain().some(e=>e.event==='semantic_secondary_proposal_omitted'));
  const invalid={...route(.9),evidence_ids:['E999']};
  assert.throws(()=>planner().accept(answer(invalid,route(.4)),{E1:{}},0));
  assert.throws(()=>planner().accept(answer(route(.4),route(.9)),{E1:{}},0),/duplicate/);
  const distinct={...route(.4),mechanism:'inspect input provenance'};
  const both=planner();
  both.accept(answer(route(.9),distinct),{E1:{}},0);
  assert.equal(both.state.totalGenerated,2);
});
