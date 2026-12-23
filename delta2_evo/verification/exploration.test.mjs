import test from 'node:test';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration,digest} from '../src/policy.mjs';
import {routeReviewPolicy} from '../src/review-timing.mjs';
import {parsePolicy,planStep,adoption} from '../src/exploration-policy.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import {runRouteWorkflow} from '../src/workflow-runtime.mjs';
import {trace} from '../evolution/receipts.mjs';

process.env.HLD_PLANNER_PROTOCOL='3';
const axes=i=>({hypothesis:'cause '+i,mechanism:'method '+i,target:'boundary '+i});
const evaluation=suitability=>({suitability,disposition:'retain',reason:'public check',evidence_ids:[]});
const route=(i,n)=>({...axes(i),evaluation:evaluation(n),evidence_ids:[],
  steps:['inspect','check'],progress_signal:'output ready',abandon_when:'incompatible'});
const model={problem:'repair',environment:'local',unknowns:[]};
const normal={task_model:model,new_routes:[route(1,0.8),route(2,0.7)],existing_evaluations:{},
  reason:'start',evidence_ids:[]};
const choose={task_model:model,choice:2,steps:['inspect','check'],suitability:0.7,dimension:'hypothesis',
  reason:'test the second premise',evidence_ids:[],progress_signal:'output ready',abandon_when:'incompatible'};
function setup(rules={}) {
  const planner=new SemanticPlanner(configuration({semanticPlannerEnabled:true,monitorEnabled:false,
    explorationPolicy:parsePolicy({version:1,rules}),reviewTimingPolicy:routeReviewPolicy}));
  planner.queue('initial');
  return planner;
}
async function run(p,replies,remaining=10) {
  p.started(10);
  const context={stage:p.active()?'route_review':'initial_plan',trigger:p.state.pending,
    routes:p.state.routes,active_route_id:p.state.active,evidence:{},control_events:{}};
  const step=planStep(p,context,seedWorkflow(),'v2');
  const calls=[];
  let executed=0;
  await runRouteWorkflow({...step,trigger:context.trigger.kind,context,
    request:async(role,prompt)=>{
      calls.push({role,prompt});remaining--;
      const result=replies.shift();
      if(result instanceof Error) throw result;
      return result;
    },
    accept:(value,guard,protocol)=>{p.accept(value,{},10,guard,protocol);return {routeId:p.state.active};},
    remainingRequests:()=>remaining,record:(event,d)=>{if(event==='delta2_workflow_executed')executed=d.nodes.length;}});
  return {calls,decision:step.decision,row:adoption(step.decision,p.state.history.at(-1),executed)};
}
test('fixed v2 retains the native prompt, timing and highest eligible route',async()=>{
  const p=setup();
  const {calls,row}=await run(p,[normal]);
  assert.deepEqual(calls,[{role:'semantic_planner',prompt:'v2'}]);
  assert.equal(row.selected,'D1');
  assert.equal(row.adopted,false);
});
test('initial two-stage selection binds the actually chosen proposal to the solver',async()=>{
  const p=setup({initial:'propose'});
  const {calls,row,decision}=await run(p,[{routes:[axes(1),axes(2)]},choose]);
  assert.deepEqual(calls.map(c=>c.role),['delta2_propose','semantic_planner']);
  assert.equal(p.active().mechanism,'method 2');
  assert.equal(row.adopted,true);
  const policy=p.config.explorationPolicy;
  const job={policy,policyId:digest(policy),source:'src',task:'task',experiment:'study'};
  const items=[{event:'delta_review_policy_loaded',sourceHash:'src',validationId:'study',taskId:'task',
    monitorEnabled:false,semanticPlannerEnabled:true,criticEnabled:true,plannerProtocol:3,
    policyId:digest(routeReviewPolicy),explorationId:job.policyId},
    {event:'evo_decision',...decision},{event:'evo_selection',...row}];
  const call={name:'read',callId:'c1',arguments:{path:'input'}};
  p.dispatch(call);
  p.observe({id:'E1',callId:'c1',executed:true,complete:true,tool:'read'});
  const receipt=p.drain().find(e=>e.event==='semantic_route_observation');
  assert.deepEqual(trace([...items,{...receipt,revision:0}],job).applied,[]);
  assert.deepEqual(trace([...items,receipt],job).applied,['initial']);
});
test('revisit uses current evaluations and validates the switch contrast',async()=>{
  const p=setup({alternatives:'revisit'});
  await run(p,[normal]);
  p.queue('route_window');
  const answer={new_routes:[],existing_evaluations:{D1:evaluation(0.3),D2:evaluation(0.9)},
    evidence_ids:[],reason:'new observation',contrast:{dimension:'target',reason:'new boundary'}};
  const {calls,row}=await run(p,[answer]);
  assert.match(calls[0].prompt,/Reassess/);
  assert.ok(row.adopted && row.switched && row.selectedAlternative);
  assert.equal(row.selected,'D2');
  p.queue('route_window');
  const ignored=await run(p,[{...answer,existing_evaluations:{D2:evaluation(0.7)}}]);
  assert.equal(ignored.row.adopted,false);
});
test('a blocked route can trigger a real three-node comparison',async()=>{
  const p=setup({blocked:'compare'});
  await run(p,[normal]);
  p.queue('failed_check_loop');
  const result=await run(p,[{routes:[axes(3),axes(4)]},
    {choice:2,check:'compare with control',continue_if:'different',switch_if:'identical',
      assessment:'unresolved',evidence_ids:[]},choose]);
  assert.ok(result.row.adopted && result.row.switched);
  assert.equal(p.active().mechanism,'method 4');
  assert.equal(p.active().steps[0],'compare with control');
});
test('budget fallback or malformed proposals do not earn credit; interrupted stream is never replayed',async()=>{
  for(const [remaining,replies] of [[2,[normal]],[10,[{},normal]]]) {
    const {row}=await run(setup({initial:'propose'}),replies,remaining);
    assert.equal(row.adopted,false);
  }
  const replies=[Error('interrupted'),normal];
  await assert.rejects(run(setup({initial:'propose'}),replies),/interrupted/);
  assert.equal(replies.length,1);
});
test('early review only on completed stagnant prefixes, respects cooldown and retracts after progress',async()=>{
  for(const rules of [{},{repeated:'advance'}]) {
    const p=setup(rules);
    await run(p,[normal]);
    const evidence={};
    for(let i=0;i<5;i++) {
      const id='E'+(i+1),callId='c'+i;
      const action={name:'read',callId,arguments:{path:'file'+(i%2)}};
      p.dispatch(action);
      const r={id,callId,executed:true,complete:true,tool:'read',key:'k'+(i%2),
        stdout:'same',before:'sha256:x',after:'sha256:x'};
      if(i===4)r.checkStatus='public_check_passed';
      evidence[id]=r;
      p.observe(r);
      p.evaluateReviewTiming(p.active(),evidence,11+i);
      if(i===3){
        assert.equal(p.due(12),false);
        assert.equal(p.due(14),!!rules.repeated);
      }
    }
    assert.equal(p.state.pending,null);
  }
});
test('rules cannot inject tasks, prose or actions outside the whitelist',()=>{
  for(const rules of [{initial:'skip'},{'task-id':'branch'},{blocked:'stop'},{alternatives:'compare'}])
    assert.throws(()=>parsePolicy({version:1,rules}));
});
