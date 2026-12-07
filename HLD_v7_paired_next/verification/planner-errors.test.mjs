import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {SemanticPlanner as Parent} from '../../HLD_v7_paired_repair/src/semantic-planner.mjs';

const {example}=JSON.parse(readFileSync(new URL('planner-errors.json',import.meta.url)));
const config={semanticPlannerEnabled:true,explorationEnabled:true,semanticMaxRoutes:3};
const evidence=Object.fromEntries(example.proposal.evidence_ids.map(id=>[id,{}]));
const message=proposal=>({new_routes:[proposal],task_model:{problem:'Replay',environment:'Local tools',unknowns:[]},
  existing_evaluations:{},reason:'Compare the observed output.',evidence_ids:[]});

test('the archived missing field reaches the next planning attempt without admitting a broken plan',t=>{
  const prev=process.env.HLD_PLANNER_PROTOCOL;
  process.env.HLD_PLANNER_PROTOCOL='3';
  t.after(()=>{if(prev===undefined)delete process.env.HLD_PLANNER_PROTOCOL;else process.env.HLD_PLANNER_PROTOCOL=prev;});
  const planner=new SemanticPlanner(config);
  const parent=new Parent(config);
  const invalid=message(example.proposal);
  assert.throws(()=>parent.accept(invalid,evidence,0),/invalid or rewritten/);
  assert.throws(()=>planner.accept(invalid,evidence,0),error=>{
    assert.match(error.message,/proposal 1: provide nonempty text for abandon_when/);
    planner.unavailable(error.message,0);
    return true;
  });
  assert.match(planner.state.lastError,/abandon_when/);
  assert.equal(planner.active(),undefined);
  const fixed={...example.proposal,abandon_when:'The measured result disagrees with the public rule.'};
  for (const bad of [{...fixed,steps:[]},{...fixed,evidence_ids:['E99999']}]) {
    assert.throws(()=>new Parent(config).accept(message(bad),evidence,0));
    assert.throws(()=>new SemanticPlanner(config).accept(message(bad),evidence,0));
  }
  const a=new Parent(config),b=new SemanticPlanner(config);
  for(const p of [a,b])p.accept(message(fixed),evidence,0);
  assert.deepEqual(a.state,b.state);
});
