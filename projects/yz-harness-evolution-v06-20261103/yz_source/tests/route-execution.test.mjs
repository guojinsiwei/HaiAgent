import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const options={taskId:'route-test',instruction:'Find the report',routeExecution:true,structuredContext:true,
  adaptiveRecovery:true,monitorEvery:10,routeWindow:30};
const pattern=[{op:'hotkey',args:['ctrl','f']},{op:'type',args:['report']}];
const goalTest={goal_ids:['G0'],missing_evidence:'Location of the requested report',
  hypothesis:'Page search can expose the requested report',support_when:'The requested report is visible in results',
  refute_when:'Completed search explicitly reports no matching report on this page'};
function answer(c,kind='switch',contract={}) {
  const active=c.planner.active(),keep=kind!=='switch',ids=c.state.recent.slice(-2).filter(id=>c.state.evidence[id].semanticRoute===active?.id);
  const routes=keep&&active?[]:[{id:'N1',hypothesis:active?'Search can locate the report':'Report can be found by scrolling',
    mechanism:active?'Use page search':'Scroll the document',target:'document',steps:['locate report','inspect report'],
    progress_signal:'report visible',abandon_when:'report unavailable',evidence_ids:ids}];
  const result={task_model:{problem:c.instruction,environment:'editor',unknowns:[]},new_routes:routes,
    evaluations:[...c.planner.state.routes.map(r=>({route_id:r.id,suitability:keep&&r.id===active?.id?0.9:0.1,
      disposition:'retain',reason:'evaluate current observations',evidence_ids:ids})),
      ...routes.map(r=>({route_id:r.id,suitability:0.9,disposition:'retain',reason:'different available workflow',evidence_ids:ids}))],
    reason:'evidence-based next step',evidence_ids:ids,contrast:{dimension:'mechanism',reason:'use search rather than scrolling'}};
  if(active)result.execution_decision={kind,reason:'previous behavior did not locate report',evidence_ids:ids,
    next_step:'Correct the local coordinate and inspect the response',
    ...(keep?{}:{contract:{route_id:'N1',change:'Use search to locate report',expected_observation:'search results show the report',
      action_pattern:pattern,max_actions:3,goal_test:goalTest,...contract}})};
  if(c.state.supplied.planner?.diagnosis_required)result.diagnosis={alternatives:[{
    hypothesis:'scrolling missed report',check:'inspect search results',difference:'search report',evidence_ids:ids}]};
  return result;
}
function plan(c,kind,contract) {c.context('planner');const a=answer(c,kind,contract);c.apply('planner',a);return a;}
function act(c,operations=[{op:'scroll',args:[-2]}],receipt='success') {
  const actions=operations.map(o=>`pyautogui.${o.op==='type'?'write':o.op}(${(o.args??[]).map(x=>JSON.stringify(x)).join(',')})`);
  c.propose({actions,actionOperations:operations,description:'Solver claims it followed the route'});
  c.observe({base64,receipt:{status:receipt,publicMessage:'native action receipt'}});
}
function setup(contract={}) {
  const c=new SUZController(options);c.observe({base64});plan(c);act(c);
  c.planner.queue('visual_monitor_stalled',['E1']);plan(c,'switch',contract);return c;
}
function review(c,status='implemented',extra={}) {
  const context=c.context('monitor'),attempt=c.routeExecution.active(),ids=[...attempt.evidence_ids];
  const value={verdict:'uncertain',reason:'task progress still unknown',evidence_ids:[ids.at(-1)],memories:[],
    route_execution_review:{attempt_id:attempt.id,route_id:attempt.route_id,status,evidence_ids:ids,
      frame_ids:[...new Set(ids.flatMap(id=>c.state.evidence[id].frame_ids))],
      observed_difference:'search controls opened and the query was typed',reason:'raw screens and native actions agree',
      outcome:'unknown',goal_assessment:{status:'unknown',goal_ids:[],evidence_ids:[],reason:'Task evidence not yet assessed'},...extra}};
  return {value,context};
}
function applyReview(c,status,extra){const {value}=review(c,status,extra);c.apply('monitor',value);}

test('selection alone is a proposal; Solver descriptions and wrong behavior cannot earn implementation',()=>{
  const c=setup();assert.equal(c.routeExecution.state.counts.proposed,1);assert.equal(c.planner.view().metrics.switches,0);
  assert.equal(c.state.events.filter(e=>e.type==='semantic_route_switched').length,0);
  act(c);const before=c.routeExecution.snapshot(),{value}=review(c);
  assert.throws(()=>c.apply('monitor',value),/native action sequence/);
  assert.deepEqual(c.routeExecution.snapshot(),before);assert.equal(c.state.lastMonitor,-1);
  applyReview(c,'deviated');assert.equal(c.routeExecution.active().status,'pending');
});

test('preparation and a multi-observation action sequence are allowed; implementation is counted once',()=>{
  const c=setup();act(c,[{op:'click',args:[10,10]}]);applyReview(c,'preparing');
  assert.equal(c.routeExecution.state.counts.implemented,0);
  act(c,[pattern[0]]);applyReview(c,'preparing');act(c,[pattern[1]]);
  const {value,context}=review(c);assert.equal(context.payload.route_execution_review_required,true);
  assert.ok(context.images.some(f=>f.id==='F0'));c.apply('monitor',value);
  assert.equal(c.routeExecution.state.counts.implemented,1);assert.equal(c.planner.view().metrics.switches,1);
  assert.equal(c.routeExecution.active().outcome,'unknown');
  assert.equal(c.routeExecution.active().status,'inconclusive');
  assert.throws(()=>c.apply('monitor',value),/unreviewed/);
  assert.equal(c.routeExecution.state.counts.implemented,1);
});

test('implemented and supported/refuted outcomes are independent, with real effect evidence',()=>{
  for(const outcome of ['supported','refuted']) {
    const c=setup();act(c,pattern);applyReview(c,'implemented',{outcome,outcome_reason:'visible expected effect assessed'});
    assert.equal(c.routeExecution.state.counts.implemented,1);assert.equal(c.routeExecution.state.counts.evaluated,1);
    assert.equal(c.routeExecution.active().outcome,outcome);
    assert.equal(c.routeExecution.active().replan_requested,outcome==='refuted');
    assert.equal(c.state.review,null);
  }
});

test('an executed route may receive its effect on a later waiting observation',()=>{
  const c=setup();act(c,pattern);applyReview(c,'implemented');
  assert.equal(c.routeExecution.active().status,'implemented');
  act(c,[{op:'sleep',args:[1]}]);applyReview(c,'implemented',{evidence_ids:['E3'],frame_ids:['F2','F3'],outcome:'supported',outcome_reason:'result appeared'});
  assert.equal(c.routeExecution.state.counts.implemented,1);assert.equal(c.routeExecution.state.counts.supported,1);
});

test('repeated old behavior exhausts a bounded window and triggers one recovery without refuting the route',()=>{
  const c=setup({max_actions:2});act(c);applyReview(c,'deviated');act(c);applyReview(c,'deviated');
  const a=c.routeExecution.active();assert.equal(a.status,'unimplemented');assert.equal(a.outcome,'unknown');
  assert.equal(c.schedule().plan,true);assert.equal(c.planner.state.pending.kind,'route_execution_unresolved');
  plan(c,'local_repair');assert.equal(c.planner.state.active,'D2');assert.equal(c.planner.state.pending,null);
  assert.equal(c.routeExecution.active().replan_requested,false);assert.equal(c.routeExecution.state.counts.proposed,1);
  assert.equal(c.context('solver').payload.route_execution.last_decision.kind,'local_repair');
});

test('coordinate-only changes cannot certify a changed mechanism even if Monitor claims implementation',()=>{
  const c=new SUZController(options);c.observe({base64});plan(c);act(c,[{op:'click',args:[165,820]}]);
  c.planner.queue('visual_monitor_stalled',['E1']);plan(c,'switch',{action_pattern:[{op:'click'}]});
  act(c,[{op:'click',args:[165,795]}]);applyReview(c,'implemented');
  assert.equal(c.routeExecution.active().status,'unimplemented');assert.equal(c.routeExecution.state.counts.implemented,0);
  assert.match(c.routeExecution.active().reviews[0].guard,/same_pointer/);
});

test('local repair and environment recovery keep the route after stalls, without manufacturing a new ID',()=>{
  for(const kind of ['local_repair','environment_recovery']) {
    const c=new SUZController(options);c.observe({base64});plan(c);act(c);
    c.planner.queue('visual_monitor_stalled',['E1']);plan(c,kind);
    assert.equal(c.planner.state.active,'D1');assert.equal(c.planner.state.nextRouteId,2);
    assert.equal(c.routeExecution.state.counts.proposed,0);
    assert.equal(c.planner.state.history.at(-1).trigger.kind,'visual_monitor_stalled');
  }
});

test('foreign, pre-switch, omitted action evidence and stale attempt IDs reject atomically',()=>{
  const cases=[{attempt_id:'RX999'}, {route_id:'D1'}, {evidence_ids:['E1','E2']},
    {evidence_ids:['E999','E2']}, {frame_ids:['F2']}, {frame_ids:['F1','F2','F999']}];
  for(const extra of cases) {
    const c=setup();act(c,pattern);const {value}=review(c,'implemented',extra),before=c.routeExecution.snapshot();
    assert.throws(()=>c.apply('monitor',value));assert.deepEqual(c.routeExecution.snapshot(),before);
  }
  const c=setup();act(c,[pattern[0]]);applyReview(c,'preparing');act(c,[pattern[1]]);
  const {value}=review(c,'implemented',{evidence_ids:['E3'],frame_ids:['F2','F3']});
  assert.throws(()=>c.apply('monitor',value),/native action sequence/);
});

test('missing or malformed reviews and failed native batches cannot receive exploration credit',()=>{
  const c=setup();act(c,pattern,'failure');let {value}=review(c);
  assert.throws(()=>c.apply('monitor',value),/native action sequence/);
  delete value.route_execution_review;assert.throws(()=>c.apply('monitor',value),/missing/);
  ({value}=review(c,'preparing',{outcome:'supported',outcome_reason:'unsupported claim'}));
  assert.throws(()=>c.apply('monitor',value),/unimplemented/);
  assert.equal(c.routeExecution.state.counts.implemented,0);
});

test('Monitor failure ends the verification window without stopping ordinary execution or fabricating results',()=>{
  const c=setup({max_actions:2});act(c,pattern);c.roleError('monitor','unavailable');
  assert.equal(c.schedule().monitor,false);assert.equal(c.routeExecution.active().status,'pending');
  act(c);c.roleError('monitor','unavailable');
  assert.equal(c.routeExecution.active().status,'inconclusive');assert.equal(c.schedule().plan,true);
  assert.equal(c.routeExecution.state.counts.implemented,0);assert.equal(c.state.halted,null);
});

test('checkpoint preserves a partially executed pattern and rejects disabled/cross-task restores',()=>{
  const c=setup();act(c,[pattern[0]]);applyReview(c,'preparing');
  c.propose({actions:['pyautogui.write("report")'],actionOperations:[pattern[1]],description:'pending query'});
  const snapshot=c.snapshot(),restored=new SUZController({...options,state:snapshot});
  restored.restoreFrames(c.state.frames.map(f=>({...f,base64})));
  restored.observe({base64,receipt:{status:'success'}});applyReview(restored,'implemented',{outcome:'supported',outcome_reason:'results visible'});
  assert.equal(restored.routeExecution.state.counts.implemented,1);assert.equal(restored.routeExecution.active().id,'RX1');
  assert.throws(()=>new SUZController({...options,routeExecution:false,state:snapshot}),/cannot disable/);
  assert.throws(()=>new SUZController({...options,taskId:'other',state:snapshot}),/cross-task/);
});

test('invalid switch contracts never partially update route IDs, counters or memory',()=>{
  const cases=[{route_id:'N2'},{action_pattern:[{op:'sleep',args:[1]}]},
    {action_pattern:[{op:'hotkey'}]},{action_pattern:[{op:'eval',args:['bad']}]},{max_actions:99}];
  for(const contract of cases) {
    const c=new SUZController(options);c.observe({base64});plan(c);act(c);c.planner.queue('visual_monitor_stalled',['E1']);
    c.context('planner');const before=structuredClone(c.planner.state),execution=c.routeExecution.snapshot();
    assert.throws(()=>c.apply('planner',answer(c,'switch',contract)));
    assert.deepEqual(c.planner.state,before);assert.deepEqual(c.routeExecution.snapshot(),execution);
  }
});

test('same-frame new plans invalidate old Monitor attempt contexts; successful task shutdown closes pending review',()=>{
  const c=setup();act(c,pattern);const {value}=review(c);
  c.planner.queue('visual_monitor_stalled',['E2']);c.context('planner');const a=answer(c);
  a.new_routes[0].hypothesis='A menu entry can locate report';a.new_routes[0].mechanism='Use the menu';
  c.apply('planner',a);assert.equal(c.routeExecution.active().id,'RX2');
  assert.throws(()=>c.apply('monitor',value),/stale/);
  assert.equal(c.routeExecution.state.counts.implemented,0);
  c.halt('visually_accepted');assert.equal(c.routeExecution.active().status,'closed');
});

test('latest-action protocol failure cannot partially commit implementation; Critic never receives route judgments',()=>{
  const c=setup();act(c,pattern);const {value}=review(c);
  value.latest_action={evidence_id:'E999',outcome:'effective',reason:'wrong evidence'};
  assert.throws(()=>c.apply('monitor',value),/latest-action/);assert.equal(c.routeExecution.state.counts.implemented,0);
  for(const stage of ['plan','audit','review']) {
    const p=c.context('critic',stage).payload;assert.equal('route_execution' in p,false);
  }
});

test('repeating the same search with renamed route prose is not an implemented mechanism change',()=>{
  const c=new SUZController(options);c.observe({base64});plan(c);act(c,pattern);
  c.planner.queue('visual_monitor_stalled',['E1']);plan(c,'switch');act(c,pattern);
  applyReview(c,'implemented');
  assert.equal(c.routeExecution.state.counts.implemented,0);
  assert.match(c.routeExecution.active().reviews[0].guard,/already_observed/);
});

test('wrong order and wrong query do not satisfy the executable action pattern',()=>{
  for(const operations of [[pattern[1],pattern[0]],[pattern[0],{op:'type',args:['different query']}],
    [{op:'type',args:['hotkey ctrl f report']}],[{op:'clipboard',args:['report']}],[{op:'sleep',args:[1]}]]) {
    const c=setup();act(c,operations);const {value}=review(c);
    assert.throws(()=>c.apply('monitor',value),/native action sequence/);
    assert.equal(c.planner.state.switches,0);
  }
});

test('periodic planning cannot interrupt pending preparation; current visual evidence is still passed through',()=>{
  const c=setup();act(c,[{op:'click',args:[20,20]}]);
  c.planner.queue('route_window',['E2']);applyReview(c,'preparing');
  assert.equal(c.schedule().plan,false);
  const ctx=c.context('solver');assert.equal(ctx.payload.route_execution.active.status,'pending');
  assert.ok(ctx.payload.evidence.E1);assert.ok(ctx.payload.evidence.E2);
  assert.ok(ctx.images.some(x=>x.id==='F2'));
  act(c,pattern);applyReview(c,'implemented',{outcome:'supported',outcome_reason:'visible result'});
  assert.equal(c.planner.state.pending,null);assert.equal(c.planner.state.switches,1);
});

test('an explicitly refuted route cannot be retained through the local-repair escape hatch',()=>{
  const c=new SUZController({...options,routeFeedback:true});c.observe({base64});plan(c);act(c);
  c.planner.queue('visual_monitor_stalled',['E1']);c.context('planner');const value=answer(c,'local_repair');
  value.route_feedback={route_id:'D1',outcome:'contradicted',reason:'premise contradicted',evidence_ids:['E1'],
    route_refuted:true,refutation:'the required feature is unavailable',checks:[{goal_id:'G0',status:'unknown',reason:'not completed'}]};
  assert.throws(()=>c.apply('planner',value),/refuted route premise/);
  assert.equal(c.planner.state.active,'D1');assert.equal(c.routeExecution.state.counts.proposed,0);
});

test('new contracts require evidence gaps and discriminating tests for immutable task goals',()=>{
  for(const goal_test of [undefined,{...goalTest,goal_ids:['G999']},{...goalTest,goal_ids:[]},
    {...goalTest,missing_evidence:''},{...goalTest,hypothesis:''},{...goalTest,refute_when:goalTest.support_when}]) {
    const c=new SUZController(options);c.observe({base64});plan(c);act(c);
    c.planner.queue('visual_monitor_stalled',['E1']);c.context('planner');
    const before=c.routeExecution.snapshot(),routes=structuredClone(c.planner.state);
    assert.throws(()=>c.apply('planner',answer(c,'switch',{goal_test})),/goal_test/);
    assert.deepEqual(c.routeExecution.snapshot(),before);assert.deepEqual(c.planner.state,routes);
  }
});

test('opening results implements search without proving a ranking hypothesis or goal progress',()=>{
  const c=setup({goal_test:{...goalTest,missing_evidence:'Top three search-term popularity ranking',
    hypothesis:'Search results expose search-term popularity',support_when:'Explicit term counts/ranks are shown',
    refute_when:'A completed page inspection shows product results only, no ranking on this page'}});
  act(c,pattern);applyReview(c,'implemented',{outcome:'unknown',outcome_reason:'Only a loading results page appeared',
    goal_assessment:{status:'none',goal_ids:[],evidence_ids:['E2'],reason:'No ranking evidence visible'}});
  assert.equal(c.routeExecution.state.counts.implemented,1);
  assert.equal(c.routeExecution.state.counts.hypothesis_supported,0);
  assert.equal(c.routeExecution.state.counts.goal_progress,0);
  assert.equal(c.routeExecution.active().status,'implemented');
  act(c,[{op:'sleep',args:[1]}]);applyReview(c,'implemented',{outcome:'refuted',outcome_reason:'Inspection completed: products only on tested page',
    goal_assessment:{status:'none',goal_ids:[],evidence_ids:['E3'],reason:'This source provides no term ranks'}});
  assert.equal(c.routeExecution.state.counts.hypothesis_refuted,1);
  assert.equal(c.routeExecution.state.counts.goal_progress,0);
  assert.equal(c.routeExecution.active().replan_requested,true);
  assert.equal(c.state.review,null);
});

test('goal progress requires original goal links and actual reviewed evidence, with atomic rejection',()=>{
  for(const goal_assessment of [undefined,{status:'progress',goal_ids:['G999'],evidence_ids:['E2'],new_evidence:'rank',reason:'seen'},
    {status:'progress',goal_ids:['G0'],evidence_ids:['E1'],new_evidence:'rank',reason:'seen'},
    {status:'progress',goal_ids:['G0'],evidence_ids:[],new_evidence:'rank',reason:'seen'},
    {status:'progress',goal_ids:['G0'],evidence_ids:['E2'],reason:'seen'}]) {
    const c=setup();act(c,pattern);const before=c.routeExecution.snapshot();
    assert.throws(()=>applyReview(c,'implemented',{goal_assessment}),/goal/);
    assert.deepEqual(c.routeExecution.snapshot(),before);
  }
  const c=setup();act(c,pattern);applyReview(c,'implemented',{
    outcome:'supported',outcome_reason:'Report identity and contents visible',
    goal_assessment:{status:'progress',goal_ids:['G0'],evidence_ids:['E2'],new_evidence:'Requested report title and body visible',reason:'Locates the requested report'}});
  assert.equal(c.routeExecution.state.counts.hypothesis_supported,1);
  assert.equal(c.routeExecution.state.counts.goal_progress,1);
  assert.equal(c.state.events.find(e=>e.type==='route_hypothesis_evaluated').task_success,null);
  const restored=new SUZController({...options,state:c.snapshot()});
  assert.equal(restored.routeExecution.state.counts.goal_progress,1);
  assert.equal(c.state.review,null);
});

test('legacy checkpoint local support is never promoted to new hypothesis or goal counters',()=>{
  const c=setup();const snapshot=c.snapshot();delete snapshot.routeExecution.active.contract.version;
  delete snapshot.routeExecution.active.contract.goal_test;
  for(const key of ['hypothesis_evaluated','hypothesis_supported','hypothesis_refuted','goal_progress'])delete snapshot.routeExecution.counts[key];
  const restored=new SUZController({...options,state:snapshot});restored.restoreFrames(c.state.frames.map(f=>({...f,base64})));
  act(restored,pattern);applyReview(restored,'implemented',{outcome:'supported',outcome_reason:'Legacy local results appeared',goal_assessment:undefined});
  assert.equal(restored.routeExecution.state.counts.supported,1);
  assert.equal(restored.routeExecution.state.counts.hypothesis_supported,0);
  assert.equal(restored.routeExecution.state.counts.goal_progress,0);
  assert.equal(restored.state.events.find(e=>e.type==='route_switch_evaluated').evaluation_scope,'legacy_local_observation');
});
