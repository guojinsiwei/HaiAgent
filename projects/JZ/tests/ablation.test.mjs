import {test} from 'node:test';
import assert from 'node:assert/strict';
import {makeArms} from '../ablation/prepare.mjs';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';
import {configId,experienceId} from '../yz_source/src/collaboration-experience.mjs';
import {SUZController} from '../yz_source/src/controller.mjs';
const record=kind=>{const x={kind,condition:'A prerequisite is unclear',avoid_when:'The prerequisite is established',lesson:'Check the prerequisite',roles:{planner:'Plan the check',solver:'Inspect the prerequisite',monitor:'Report the outcome'},signals:['prerequisite']};return {...x,id:experienceId(x)};};
const config=(experiences,workflow)=>({schema_version:1,mode:'enforce',experiences,workflow,version_id:configId(experiences,null,workflow)});
test('four arms isolate experience types and keep evaluation frozen',()=>{
  const graph=structuredClone(BASE_MAIN_WORKFLOW);graph.max_model_requests-=1;
  const learned=config([record('task'),record('collaboration')],graph),initial=config([],BASE_MAIN_WORKFLOW);
  const arms=makeArms({role_model:'same',api_key:'secret',collaboration_registry:{},budget_cny:1},learned,initial);
  assert.equal(Object.keys(arms).length,4);
  for(const c of Object.values(arms)){assert.equal(c.allow_live,false);assert.equal(c.collaboration_learning.enabled,false);assert.equal(c.api_key,undefined);assert.equal(c.role_model,'same');}
  assert.equal(arms.without_local.task_memory_enabled,false);
  assert.deepEqual(arms.without_local.collaboration_evolution,arms.full.collaboration_evolution);
  assert.deepEqual(arms.without_task.collaboration_evolution.experiences.map(e=>e.kind),['collaboration']);
  assert.deepEqual(arms.without_task.collaboration_evolution.workflow,graph);
  assert.deepEqual(arms.without_collaboration.collaboration_evolution.workflow,BASE_MAIN_WORKFLOW);
  assert.deepEqual(arms.without_collaboration.collaboration_evolution.experiences.map(e=>e.kind),['task']);
  assert.equal(learned.experiences.length,2);
});
test('memory-disabled arm is pinned in checkpoint and refuses memory contamination',()=>{
  const options={taskId:'ablation',instruction:'Open settings',taskMemoryEnabled:false};
  const c=new SUZController(options),state=c.snapshot();
  assert.equal(state.taskMemoryEnabled,false);
  assert.equal(new SUZController({...options,state:structuredClone(state)}).memory.state.items.length,0);
  assert.throws(()=>new SUZController({...options,taskMemoryEnabled:true,state:structuredClone(state)}),/checkpoint/);
  state.memory.items.push({id:'M1'});
  assert.throws(()=>new SUZController({...options,state}),/fresh empty memory/);
});
