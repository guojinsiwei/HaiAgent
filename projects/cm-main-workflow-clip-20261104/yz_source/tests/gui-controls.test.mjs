import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {nativeKey} from '../src/gui-controls.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const options={taskId:'controls',instruction:'Find and save the report',hldControls:true,adaptiveRecovery:true,structuredContext:true,monitorEvery:99};
const click=[{op:'click',args:[10,10]}],scroll=[{op:'scroll',args:[-2]}];
function make(extra={}) {const c=new SUZController({...options,...extra});c.observe({base64:png});return c;}
function propose(c,ops=click) {return c.propose({actions:ops.map(x=>`pyautogui.${x.op}(${JSON.stringify(x.args).slice(1,-1)})`),
  actionOperations:ops,description:'native action'});}
function act(c,ops=click,status='success',metrics=null) {
  const p=propose(c,ops);assert.equal(p.allowed,true,p.reason);c.observe({base64:png,receipt:{status,publicMessage:'fixture receipt'},metrics});
}
function update(c,value) {c.context('solver');return c.control({action:'update',value});}
function basis(c,ids=[c.state.recent.at(-1)]) {return {evidence_ids:ids,frame_ids:[...new Set([...ids.flatMap(e=>c.state.evidence[e].frame_ids),c.state.current])]};}
function monitor(c,hld_update,extra={}) {
  c.context('monitor');c.apply('monitor',{verdict:'uncertain',reason:'fixture visual interpretation',
    evidence_ids:[c.state.recent.at(-1)],memories:[],hld_update,...extra});
}
const object=c=>({id:'doc',label:'document',value:'Report draft',frame_id:c.state.current});
const goal=(id,depends_on=[])=>({id,description:'Inspect report milestone',expected:'Report visible',depends_on,
  object_ids:['doc'],obligation_ids:['G0'],temporal_scope:'final_state'});
function plan(c,kind='local_repair') {
  const ctx=c.context('planner'),active=c.planner.active(),rs=Object.keys(ctx.payload.control_events??{}),eids=rs.length?rs.slice(-3):[];
  const routes=active?[]:[{id:'N1',hypothesis:'Find report',mechanism:'Inspect menu',target:'document',steps:['open','inspect'],
    progress_signal:'report visible',abandon_when:'report absent',evidence_ids:eids}];
  const a={task_model:{problem:c.instruction,environment:'editor',unknowns:[]},new_routes:routes,
    evaluations:[...c.planner.state.routes,...routes].map(r=>({route_id:r.id,suitability:.9,disposition:'retain',reason:'repair current behavior',evidence_ids:eids})),
    reason:'repair action format',evidence_ids:eids,contrast:{dimension:'mechanism',reason:'inspect actual controls'}};
  if(active)a.execution_decision={kind,reason:'control protocol obstruction',evidence_ids:eids,next_step:'Inspect menu using literal click'};
  if(ctx.payload.diagnosis_required)a.diagnosis={alternatives:[{hypothesis:'proposal malformed',check:'inspect actual control',difference:'use native literal call',evidence_ids:eids}]};
  c.apply('planner',a);
}

test('native failures are blocked before dispatch; renamed prose and keyword formatting cannot evade identity',()=>{
  const c=make();act(c,click,'failure');const before=c.state.transitions.length;
  const denied=propose(c,[{op:'click',args:[],kwargs:{x:10,y:10,clicks:1,button:'left'}}]);
  assert.equal(denied.allowed,false);assert.equal(c.state.pendingAction,null);assert.equal(c.state.transitions.length,before);
  assert.equal(c.controls.clock.state.controls.at(-1).executed,false);
  assert.equal(nativeKey(click),nativeKey([{op:'click',args:[10,10],kwargs:{interval:2,button:'left'}}]));
  assert.equal(propose(c,[{op:'click',args:[11,10]}]).allowed,true);
});
test('unknown and successful native receipts do not become failure bans from unchanged pixels',()=>{
  for(const status of ['unknown','success']){const c=make();act(c,click,status);assert.equal(propose(c).allowed,true);}
});
test('observed scene changes permit a previously failed action and keep old failures archived',()=>{
  const c=make();act(c,click,'failure');act(c,scroll,'success',{pixel_sha256:'a'.repeat(64),changed_pixel_fraction:.2});
  assert.equal(propose(c).allowed,true);assert.equal(Object.keys(c.controls.state.failures).length,1);
});
test('one discriminating retry needs newer actual inspection and cannot be renewed by new failure ID',()=>{
  const c=make();act(c,click,'failure');
  assert.throws(()=>update(c,{retry:{failure_id:'E1',reason:'try again',...basis(c)}}),/newer nonfailed/);
  act(c,scroll);update(c,{retry:{failure_id:'E1',reason:'inspected the target again',...basis(c)}});
  act(c,click,'failure');assert.equal(propose(c).allowed,false);
  act(c,scroll);assert.throws(()=>update(c,{retry:{failure_id:'E3',reason:'again',...basis(c)}}),/unused allowance/);
});
test('three control refusals trigger same-frame planning without manufacturing E evidence',()=>{
  const c=make({routeExecution:true});plan(c);
  for(let i=0;i<3;i++)c.control({action:'reject',reason:'invalid native proposal'});
  assert.equal(c.schedule().plan,true);assert.equal(c.planner.state.pending.kind,'control_rejection_stall');
  assert.deepEqual(c.state.recent,[]);plan(c);
  assert.equal(c.planner.state.active,'D1');assert.equal(c.schedule().plan,false);
  assert.equal(c.controls.clock.state.controls.length,3);assert.equal(c.routeExecution.state.counts.proposed,0);
});
test('control recovery can interrupt a blocked route attempt without claiming that attempt was executed',()=>{
  const c=make({routeExecution:true});plan(c);act(c);
  // Pending attempt emulates a selected route awaiting its first native action.
  c.routeExecution.plan('D0','D1',{kind:'switch'},{baseline_evidence_ids:['E1'],action_pattern:click,dimension:'mechanism',max_actions:3},c.state.step);
  for(let i=0;i<3;i++)c.control({action:'reject',reason:'no executable action'});
  assert.equal(c.schedule().plan,true);plan(c);assert.equal(c.routeExecution.state.counts.implemented,0);
});
test('rejection recovery preserves a previous anomaly while supplying R evidence to the new planning turn',()=>{
  const c=make({routeExecution:true});plan(c);c.planner.queue('completion_mismatch',[]);
  for(let i=0;i<3;i++)c.control({action:'reject',reason:'no executable action'});
  assert.equal(c.planner.state.pending.kind,'control_rejection_stall');
  assert.equal(c.planner.state.pending.interrupted_trigger.kind,'completion_mismatch');
  plan(c);assert.equal(c.schedule().plan,false);assert.equal(c.state.review,null);
});
test('object-bound memory changes from observed to recheck and newer contradictions persist',()=>{
  const c=make();act(c);monitor(c,{objects:[object(c)]},{memories:[{kind:'finding',conclusion:'Report draft exists',
    condition:'Document remains open',evidence_ids:['E1'],gui_object_ids:['doc']}]});
  const mid=c.memory.state.items[0].id;
  assert.match(c.context('solver').payload.memory[0].applicability,/gui_conditions_observed/);
  act(c);assert.match(c.context('solver').payload.memory[0].applicability,/changed_or_unknown/);
  update(c,{memory_corrections:[{ids:[mid],reason:'report state contradicts earlier claim',...basis(c)}]});
  assert.match(c.context('solver').payload.memory[0].applicability,/disputed/);
  assert.equal(c.planner.state.pending.kind,'memory_contradiction');
});
test('memory correction rejects same-age, foreign and missing visual evidence atomically',()=>{
  const c=make();act(c);monitor(c,{objects:[object(c)]},{memories:[{kind:'finding',conclusion:'Report exists',condition:'Report visible',evidence_ids:['E1']}]});
  const saved=c.controls.snapshot(),mid=c.memory.state.items[0].id;
  assert.throws(()=>update(c,{objects:[{...object(c),value:'changed'}],memory_corrections:[{ids:[mid],reason:'contradiction',...basis(c)}]}),/newer evidence/);
  assert.deepEqual(c.controls.snapshot(),saved);
});
test('unbound history never gains current applicability and old evidence cannot acquire a current object binding',()=>{
  const c=make();act(c);monitor(c,{objects:[object(c)]},{memories:[{kind:'finding',conclusion:'Report exists',
    condition:'Report visible',evidence_ids:['E1']}]});
  assert.match(c.context('solver').payload.memory[0].applicability,/changed_or_unknown/);
  act(c);monitor(c,{objects:[object(c)]},{memories:[{kind:'finding',conclusion:'Old report is current',
    condition:'Report visible',evidence_ids:['E1'],gui_object_ids:['doc']}]});
  assert.equal(c.memory.state.items.length,1);
  assert.ok(c.state.events.some(e=>e.type==='memory_rejected'&&e.reason.includes('latest executed')));
});
test('subgoal frontier advances only on current bound observations; dependency edits reopen downstream proof',()=>{
  const c=make();update(c,{objects:[object(c)],subgoals:[goal('S1'),goal('S2',['S1'])]});
  assert.equal(c.controls.view(c).subgoals.active,'S1');act(c,scroll);
  monitor(c,{objects:[object(c)],goal_reviews:[{id:'S1',revision:1,status:'observed',reason:'report visible',...basis(c)}]});
  assert.equal(c.controls.view(c).subgoals.active,'S2');act(c,scroll);
  monitor(c,{objects:[object(c)],goal_reviews:[{id:'S2',revision:1,status:'observed',reason:'second milestone visible',...basis(c)}]});
  assert.equal(c.controls.view(c).subgoals.active,null);assert.equal(c.state.review,null);
  update(c,{subgoals:[goal('S1')]});assert.equal(c.controls.state.goals.S2.status,'needs_recheck');
  assert.equal(c.controls.view(c).subgoals.active,'S1');
});
test('GUI writes invalidate final-state proofs; historical event proofs retain their event attribution',()=>{
  const c=make();update(c,{objects:[object(c)],subgoals:[{...goal('S1'),temporal_scope:'historical_event'},goal('S2',['S1'])]});
  act(c,scroll);monitor(c,{objects:[object(c)],goal_reviews:[{id:'S1',revision:1,status:'observed',reason:'event witnessed',...basis(c)}]});
  act(c,scroll);monitor(c,{objects:[object(c)],goal_reviews:[{id:'S2',revision:1,status:'observed',reason:'final state witnessed',...basis(c)}]});
  act(c);assert.equal(c.controls.state.goals.S1.status,'observed');assert.equal(c.controls.state.goals.S2.status,'needs_recheck');
});
test('cyclic and unknown dependency graphs reject atomically without mutating task obligations',()=>{
  const c=make(),saved=c.controls.snapshot(),obligations=structuredClone(c.state.obligations);
  assert.throws(()=>update(c,{objects:[object(c)],subgoals:[goal('S1',['S2']),goal('S2',['S1'])]}),/cyclic/);
  assert.deepEqual(c.controls.snapshot(),saved);assert.deepEqual(c.state.obligations,obligations);
  assert.throws(()=>update(c,{objects:[object(c)],subgoals:[goal('S1',['S9'])]}),/unknown subgoal/);
});
test('Solver cannot certify subgoals and Monitor cannot use WAIT or another goal revision',()=>{
  const c=make();update(c,{objects:[object(c)],subgoals:[goal('S1')]});act(c,[{op:'sleep',args:[1]}]);
  const r={id:'S1',revision:1,status:'observed',reason:'claimed complete',...basis(c)};
  assert.throws(()=>update(c,{goal_reviews:[r]}),/belong to Monitor/);
  assert.throws(()=>monitor(c,{goal_reviews:[r]}),/waiting or failed/);
  act(c,scroll);assert.throws(()=>monitor(c,{goal_reviews:[{...r,revision:99,...basis(c)}]}),/stale/);
});
test('history pages original evidence and pins raw old images without performing actions',()=>{
  const c=make();for(let i=0;i<8;i++)act(c,scroll);
  const before=c.state.transitions.length;c.context('solver');
  const reply=c.control({action:'history',request:{id:'E1',offset:0,limit:40}});
  assert.equal(reply.next_offset,40);assert.equal(reply.partial,true);
  const ctx=c.context('solver');assert.ok(ctx.images.some(f=>f.id==='F0'));assert.ok(ctx.payload.evidence.E1);
  assert.equal(c.state.transitions.length,before);assert.equal(c.state.pendingAction,null);
  c.control({action:'history',request:{query:'scroll',offset:0,limit:6000}});
  assert.ok(c.controls.state.history.text.includes('E1'));
  for(const req of [{id:'E999'},{id:'../../secret'},{id:'toString'},{id:'E1',offset:-1}])
    assert.throws(()=>c.control({action:'history',request:req}));
});
test('receipt probe creates an attributed measurement and requires a result-linked next action',()=>{
  const c=make();update(c,{experiment:{hypothesis:'dispatch accepted',supports:'success receipt',refutes:'failure receipt',
    action_pattern:click,max_actions:2,measurement:{kind:'receipt',supports:'success',refutes:'failure'}}});
  act(c);const r=c.controls.state.experiments.at(-1);assert.equal(r.status,'supported');assert.equal(r.semantic_verified,false);
  assert.equal(propose(c,scroll).allowed,false);
  update(c,{result_decision:{result_id:r.id,action:'verify',reason:'dispatch does not prove effect; inspect result'}});
  act(c,scroll);assert.equal(c.state.evidence.E2.action.result_decision.result_id,r.id);assert.equal(r.task_success,null);
  assert.ok(c.state.events.some(e=>e.type==='exploration_followup_observed'));
});
test('pixel measurement ambiguous values stay unknown; malformed thresholds reject atomically',()=>{
  const c=make();const e={hypothesis:'visible update',supports:'large pixel change',refutes:'negligible pixel change',
    action_pattern:click,max_actions:1,measurement:{kind:'pixel_change',supports_gte:.2,refutes_lte:.01}};
  assert.throws(()=>update(c,{experiment:{...e,measurement:{kind:'pixel_change',supports_gte:0,refutes_lte:.1}}}),/separate/);
  update(c,{experiment:e});act(c,click,'success',{pixel_sha256:'b'.repeat(64),changed_pixel_fraction:.1});
  assert.equal(c.controls.state.experiments[0].status,'unknown');assert.equal(c.controls.state.experiments[0].source,'pixel_measurement');
});
test('visual probes cannot be certified from wrong actions and unresolved windows produce unknown',()=>{
  const c=make();update(c,{experiment:{hypothesis:'search finds report',supports:'result visible',refutes:'no result',
    action_pattern:[{op:'hotkey',args:['ctrl','f']}],max_actions:1,measurement:{kind:'visual'}}});
  act(c,scroll);assert.equal(c.schedule().monitor,true);
  assert.throws(()=>monitor(c,{experiment_review:{id:'X1',outcome:'supported',reason:'asserted',...basis(c)}}),/contracted/);
  monitor(c,{experiment_review:{id:'X1',outcome:'pending',reason:'no search yet',...basis(c)}});
  assert.equal(c.controls.state.experiments[0].status,'unknown');
});
test('visual probe evaluation uses actual action plus current screenshots, with no task success inference',()=>{
  const c=make();update(c,{experiment:{hypothesis:'menu opens',supports:'menu visible',refutes:'menu missing',
    action_pattern:click,max_actions:2,measurement:{kind:'visual'}}});act(c);
  monitor(c,{experiment_review:{id:'X1',outcome:'refuted',reason:'menu absent after actual click',...basis(c)}});
  assert.equal(c.controls.state.experiments[0].status,'refuted');assert.equal(c.state.review,null);
});
test('failed or missing Monitor reviews exhaust probe windows without inventing a negative result',()=>{
  const c=make();update(c,{experiment:{hypothesis:'menu opens',supports:'menu visible',refutes:'menu missing',action_pattern:click,
    max_actions:1,measurement:{kind:'visual'}}});act(c);c.roleError('monitor','invalid response');
  assert.equal(c.controls.state.experiments[0].status,'unknown');assert.equal(c.state.halted,null);
});
test('changing route closes an outstanding probe as unknown and preserves its history',()=>{
  const c=make({routeExecution:true});plan(c);
  update(c,{experiment:{hypothesis:'menu opens',supports:'menu visible',refutes:'menu absent',action_pattern:click,
    max_actions:3,measurement:{kind:'visual'}}});act(c);
  c.controls.planned('D2');
  assert.equal(c.controls.state.activeExperiment,null);assert.equal(c.controls.state.experiments[0].status,'unknown');
  assert.deepEqual(c.controls.state.experiments[0].evidence_ids,['E1']);
});
test('old relevant exploration results survive recent-result pressure and expose original conditions',()=>{
  const c=make();
  for(let n=0;n<8;n++) {
    update(c,{experiment:{hypothesis:n===0?'Find and save the report':'Unrelated fixture dispatch',supports:'accepted',refutes:'failed',
      action_pattern:click,max_actions:1,measurement:{kind:'receipt',supports:'success',refutes:'failure'}},
      ...(n?{result_decision:{result_id:`X${n}`,action:'revise',reason:'use last dispatch result to select the next probe'}}:{})});
    act(c);
  }
  const selected=c.context('solver').payload.hld_controls.experiments;
  assert.ok(selected.some(x=>x.id==='X1'));assert.ok(selected.some(x=>x.id==='X8'));assert.ok(selected.length<=4);
  assert.equal(selected.find(x=>x.id==='X1').conditions.frame_id,'F0');
  assert.equal(selected.find(x=>x.id==='X1').semantic_verified,false);
});
test('new metadata cannot partially survive a rejected ordinary Monitor protocol',()=>{
  const c=make();act(c);const before=c.controls.snapshot();
  assert.throws(()=>monitor(c,{objects:[object(c)]},{latest_action:{evidence_id:'E99',outcome:'effective',reason:'wrong'}}),/latest-action/);
  assert.deepEqual(c.controls.snapshot(),before);
});
test('snapshot preserves refusal clocks, failures, goals and probe state; Critic sees no process claims',()=>{
  const c=make();update(c,{objects:[object(c)],subgoals:[goal('S1')]});act(c,click,'failure');propose(c);
  const state=c.snapshot(),restored=new SUZController({...options,state});
  restored.restoreFrames(c.state.frames.map(f=>({...f,base64:png})));
  assert.equal(propose(restored).allowed,false);assert.equal(restored.controls.clock.state.controls.length,2);
  assert.equal(restored.controls.state.goals.S1.status,'pending');
  const critic=restored.context('critic');assert.equal(critic.payload.hld_controls,undefined);assert.equal(critic.payload.control_events,undefined);
  assert.throws(()=>new SUZController({...options,hldControls:false,state}),/cannot disable/);
});
