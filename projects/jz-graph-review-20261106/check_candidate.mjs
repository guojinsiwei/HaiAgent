// Native interpreter smoke test using synthetic accepted role responses.
// This does not replay a real task, invoke a model, operate a GUI or prove benefit.
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';

const [runtimeArg,candidateArg]=process.argv.slice(2);
if(!runtimeArg||!candidateArg)throw Error('usage: node check_candidate.mjs RUNTIME CANDIDATE_JSON_PATH_OR_JSON');
const runtime=path.resolve(runtimeArg);
const bytes=candidateArg.trimStart().startsWith('{')?Buffer.from(candidateArg):fs.readFileSync(candidateArg);
const candidate=JSON.parse(bytes),load=relative=>import(pathToFileURL(path.join(runtime,relative)).href);
const {SUZController}=await load('yz_source/src/controller.mjs');
const {configId}=await load('yz_source/src/collaboration-experience.mjs');
const {BASE_MAIN_WORKFLOW,validateMainWorkflow}=await load('yz_source/src/main-workflow.mjs');
const proposed=validateMainWorkflow(candidate.workflow);
const canonical=x=>Array.isArray(x)?x.map(canonical):x&&typeof x==='object'?
  Object.fromEntries(Object.keys(x).sort().map(k=>[k,canonical(x[k])])):x;
const digest=x=>createHash('sha256').update(JSON.stringify(canonical(x))).digest('hex');
assert.notEqual(digest(proposed),digest(BASE_MAIN_WORKFLOW),'candidate must change the parent graph');
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const ptr=x=>({run_id:x.run_id,frame_id:x.frame_id});
function snapshot(c) {
  return {step:c.state.step,current:c.state.current,contractReady:c.state.contractReady,
    lastPlan:c.state.lastPlan,lastMonitor:c.state.lastMonitor,evidence:c.state.evidence,
    transitions:c.state.transitions,planner:c.planner.state,semantic:c.semantic.state,
    feedback:c.state.feedback,recoveryItems:c.state.recoveryItems};
}
function setup(graph) {
  const c=new SUZController({taskId:'synthetic-model-graph-execution',instruction:'Inspect editor',
    structuredContext:true,adaptiveRecovery:true,activeVerification:true,
    collaborationEvolution:{schema_version:1,mode:'enforce',version_id:configId([],null,graph),experiences:[],workflow:graph}});
  c.observe({base64:png});
  c.context('critic','plan');c.apply('critic',{obligations:[{id:'G1',quote:'editor',predicate:'editor inspected'}]},'plan');
  c.context('planner');c.apply('planner',{task_model:{problem:'Inspect editor',environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Inspect visible editor',mechanism:'Inspect menu',target:'editor',
      steps:['Inspect menu','Check view'],progress_signal:'Menu visible',abandon_when:'Menu unavailable',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'Editor visible',evidence_ids:[]}],
    evidence_ids:[],reason:'Inspect editor',collaboration_review:[]});
  for(let i=0;i<2;i++) {
    c.context('solver');c.propose({actions:['pyautogui.click(20,20)'],description:'Synthetic inspect action'});
    c.observe({base64:png,receipt:{status:'success',publicMessage:'Synthetic fixture, no GUI executed'}});
  }
  c.context('converter');
  c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'document',
    visible_facts:['Editor visible'],unknowns:[]},
    transitions:c.state.transitions.map(t=>({evidence_id:t.id,before_frame_id:t.before,after_frame_id:t.after,
      operation:'Synthetic inspect action',observed_changes:[],unchanged:['Editor remains visible'],unknowns:[]})),
    segments:[{summary:'Synthetic inspection transitions',evidence_ids:c.state.recent.slice()}]});
  assert.equal(c.schedule().plan,false,'fixture must not already schedule Planner');
  assert.equal(c.schedule().monitor,true,'fixture must reach scheduled Monitor');
  return c;
}
function execute(graph,scenario) {
  const c=setup(graph),before=digest(snapshot(c)),run=c.mainStart();
  let op=c.mainNext(ptr(run));
  assert.equal(op.operation?.role,'monitor',JSON.stringify(op));
  c.context('monitor');c.apply('monitor',{verdict:scenario.verdict,reason:'Synthetic accepted semantic review',
    evidence_ids:c.state.recent.slice(),latest_action:{evidence_id:c.state.recent.at(-1),outcome:scenario.outcome,
      reason:scenario.reason,next_step:'Inspect the target before repeating the action'},memories:[],collaboration_review:[]});
  if(scenario.resolve)c.state.recoveryItems.forEach(item=>{item.status='resolved';});
  const after=digest(snapshot(c)),schedule=c.schedule();
  const recorded=c.mainRecord({...ptr(op),token:op.token,outcome:'success'});
  assert.equal(recorded.status,'ready',JSON.stringify(recorded));
  op=c.mainNext(ptr(run));
  assert.equal(op.status,'operation',JSON.stringify(op));
  return {before_native_sha256:before,after_monitor_native_sha256:after,native_schedule:schedule,
    next_operation:op.operation,branch_events:c.state.events.filter(e=>e.type==='main_workflow_branch')
      .map(({node_id,matched,next})=>({node_id,matched,next}))};
}
const scenarios=[
  {id:'ineffective_action',verdict:'uncertain',outcome:'ineffective',reason:'The menu did not open',candidate_role:'planner'},
  {id:'same_pixel_focus_uncertain',verdict:'uncertain',outcome:'uncertain',reason:'Focus may have changed without a pixel change',candidate_role:null},
  {id:'effective_action',verdict:'progress',outcome:'effective',reason:'The expected result is visible',candidate_role:null},
  {id:'resolved_recovery',verdict:'uncertain',outcome:'ineffective',reason:'The issue was resolved in this synthetic state',resolve:true,candidate_role:null},
];
const results=[];
for(const scenario of scenarios) {
  const parent=execute(BASE_MAIN_WORKFLOW,scenario),result=execute(proposed,scenario);
  assert.equal(parent.before_native_sha256,result.before_native_sha256,'paired fixtures must share native inputs');
  assert.equal(parent.after_monitor_native_sha256,result.after_monitor_native_sha256,'paired accepted Monitor states must match');
  assert.equal(parent.next_operation.type,'solver','unchanged parent should proceed to Solver');
  if(scenario.candidate_role)assert.equal(result.next_operation.role,scenario.candidate_role);
  else assert.equal(result.next_operation.type,'solver');
  results.push({scenario:scenario.id,passed:true,parent,candidate:result});
}
console.log(JSON.stringify({schema_version:1,status:'passed',scope:'synthetic_native_interpreter',
  model_calls:0,gui_actions:0,real_task_benefit_proven:false,
  candidate_input_sha256:createHash('sha256').update(bytes).digest('hex'),
  parent_graph_sha256:digest(BASE_MAIN_WORKFLOW),candidate_graph_sha256:digest(proposed),results},null,2));
