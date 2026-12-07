import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import test from 'node:test';
import {FullTask} from '../src/full-task.mjs';
import {Policy, actionKey} from '../src/policy.mjs';

const fixture=JSON.parse(await readFile(new URL('./fixtures/goal-proofs.json',import.meta.url)));
const scope='sha256:'+'a'.repeat(64);
const args={command:'node metric.cjs'};
const call=(arguments_,id)=>({name:'bash',arguments:arguments_,callId:id});
const success=(stdout='{"accuracy":0.8}')=>({executed:true,complete:true,exitCode:0,stdout,stderr:''});
function taskWithRoute() {
  const config={workspace:'/app',semanticPlannerEnabled:true};
  const task=new FullTask(config), policy=new Policy(config);
  Object.assign(task.planner.state,{phase:'solving',active:'D1',revision:1,routes:[{
    id:'D1',status:'active',executions:0,complete_observations:0,public_checks:0,
    evidence_ids_observed:[],memory_use:[],steps:['measure','verify']} ]});
  task.state.scope=scope;
  return {task,policy};
}
for(const [name,archive] of Object.entries(fixture)) {
  test(name+' replays the archived registered goal proofs through native observation',()=>{
    const {task,policy}=taskWithRoute();
    task.goals.define({subgoal_plan:Object.values(archive.goals).map(x=>x.definition)});
    for(const [id,x] of Object.entries(archive.goals))task.goals.state.items[id].revision=x.revision;
    for(const row of Object.values(archive.rows)) {
      task.state.evidenceNext=Number(row.id.slice(1));
      const c=call(row.arguments,'replay-'+row.id);
      task.planner.dispatch(c);
      const {row:observed}=task.observe(c,row,row.before,row.after,row.dependenciesBefore,row.dependenciesAfter,policy,'archived native receipt');
      const expected=Object.entries(archive.goals).filter(([,x])=>x.proof.evidence===row.id);
      const proof=expected.map(([goal_id,x])=>({goal_id,revision:x.revision,evidence_id:row.id,targets:x.proof.dependencies}));
      assert.equal(observed.checkStatus,'unknown');
      const event=task.planner.drain().findLast(e=>e.event==='semantic_route_observation');
      if(name==='bn-fit-modify') {
        // E60 proved only a row count. This replay has no artifact bytes,
        // so neither it nor the dependent E61/E62 can establish the goals.
        assert.equal(observed.goalProofs,undefined);
        assert.equal(event.goal_proofs,undefined);
        assert.equal(task.goals.countObligations()[0].status,'unverified');
      } else {
        assert.deepEqual(observed.goalProofs,proof);
        assert.deepEqual(event.goal_proofs,proof);
      }
      assert.equal(event.task_success,null);
    }
    assert.equal(task.goals.currentProofs().length,name==='bn-fit-modify'?0:Object.keys(archive.goals).length);
    task.goals.sync({},true);
    assert.deepEqual(task.goals.currentProofs(),[]);
  });
}

test('explicit local proof copies the observed arguments on a deliberate revision; wrong or superseded receipts give no credit',()=>{
  const {task,policy}=taskWithRoute(), deps={'model.pt':'file:stable'};
  task.goals.define({subgoal_plan:[{id:'G1',title:'Load model',acceptance:'Model loads',targets:['model.pt'],depends_on:[],
    verification:{arguments:{command:'python old-check.py'},stdout_contains:['strict load OK']}}]});
  const c=call({command:'python check.py --strict',workdir:'/app'},'load');
  task.observe(c,success('strict load OK'),scope,scope,deps,deps,policy,'test');
  const binding={subgoal_id:'G1',evidence_id:'E1',revision:1};
  const miss=task.metadata({verification_evidence:binding}).verification;
  assert.match(miss.ignored,/command does not match/);
  assert.equal(miss.observed_command,c.arguments.command);
  assert.deepEqual(task.goals.currentProofs(),[]);
  const correction={id:'G1',expected_revision:1,reason:'Use the recorded strict-load public check',
    verification:{arguments_from_evidence:'E1',stdout_contains:['strict load OK']}};
  const accepted=task.metadata({subgoal_update:correction,verification_evidence:{...binding,revision:2}});
  assert.deepEqual(accepted.verification.goalProofs,[{goal_id:'G1',revision:2,evidence_id:'E1',targets:deps}]);
  task.goals.sync({'model.pt':'file:changed'});
  assert.deepEqual(task.goals.currentProofs(),[]);
  const c2=call(c.arguments,'worse');
  task.observe(c2,{...success('broken'),exitCode:1},scope,scope,deps,deps,policy,'test');
  delete task.state.evidence.E2;
  assert.match(task.metadata({verification_evidence:{...binding,revision:2}}).verification.ignored,/later execution/);
});

test('a declared semantic metric becomes a single experiment only on matching execution and receipt',()=>{
  const {task,policy}=taskWithRoute();
  const route=task.planner.active();
  route.memory_use=[{id:'M1',decision:'recheck'}];
  const experiment={hypothesis:'accuracy is adequate',alternative:'accuracy remains low',measurement:'Public dataset accuracy',
    supports:{field:'stdout',metric:'accuracy',op:'gte',value:0.9},
    refutes:{field:'stdout',metric:'accuracy',op:'lt',value:0.9}};
  assert.throws(()=>task.registerRouteProbe({arguments:args,exploration:experiment,memory_ids:['M2']}),/memory IDs/);
  task.registerRouteProbe({arguments:args,exploration:experiment,memory_ids:['M1']});
  const other=call({...args,workdir:'/else'},'other');
  assert.equal(task.before(other,policy,scope).allowed,true);
  assert.equal(policy.state.inflight.other,undefined);
  const c=call({...args,description:'measure public accuracy'},'measured');
  assert.equal(task.before(c,policy,scope).allowed,true);
  assert.equal(policy.state.experiments.length,0);
  task.planner.dispatch(c);
  task.observe(c,success(),scope,scope,{}, {},policy,'test');
  const [record]=policy.state.experiments;
  assert.equal(record.evidence_id,'E1'); assert.equal(record.status,'refuted');
  assert.equal(record.route_id,'D1'); assert.deepEqual(record.memory_ids,['M1']);
  assert.equal(record.task_success,null);assert.equal(record.causal_benefit_proven,false);
  assert.equal(task.before({...c,callId:'again'},policy,scope).allowed,true);
  assert.equal(policy.state.inflight.again,undefined);
});

test('feedback on an actually blocked proposal records a subsequently executed alternative without claiming causal gain',()=>{
  const {task,policy}=taskWithRoute(), failed=call(args,'first'), fail={...success(''),exitCode:1,stderr:'invalid input'};
  task.observe(failed,fail,scope,scope,{}, {},policy,'first');
  task.memory.admit({kind:'blocker',conclusion:'Recorded failure',condition:'same input',commandKey:actionKey(failed),targets:[],evidence_ids:['E1']},
      task.state.evidence,['E1'],scope,{},'observer');
  const denied=task.before({...failed,callId:'blocked'},policy,scope,{});
  assert.equal(denied.allowed,false);assert.deepEqual(denied.memory_ids,['M1']);
  const revised=call({command:'node independent.cjs'},'changed');
  assert.equal(task.before(revised,policy,scope,{}).allowed,true);assert.equal(task.effects.state.stats.changed_actions,0);
  task.observe(revised,success('checked alternative'),scope,scope,{}, {},policy,'second');
  const effect=task.effects.drain().find(x=>x.event==='memory_followup_outcome');
  assert.equal(effect.proposal_call_id,'blocked');assert.equal(effect.callId,'changed');assert.equal(effect.action_changed,true);
  assert.equal(effect.causal_benefit_proven,false);assert.equal(task.effects.state.stats.changed_actions,1);
});
