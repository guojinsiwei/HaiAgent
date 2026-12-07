import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function setup(options={}) {
  const c=new SUZController({taskId:'upgrade',instruction:'Save report.txt',...options});
  c.observe({base64:png});c.context('critic','plan');
  c.apply('critic',{obligations:[{id:'G1',quote:'report.txt',predicate:'correct saved file'}]},'plan');
  c.context('planner');c.apply('planner',{
    task_model:{problem:'save report',environment:'editor',unknowns:[]},
    new_routes:[1,2].map(n=>({id:'N'+n,hypothesis:'premise '+n,mechanism:'workflow '+n,target:'report.txt',
      steps:['inspect document','save and reopen'],progress_signal:'saved exact file',abandon_when:'wrong file',evidence_ids:[]})),
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'visible',evidence_ids:[]},
      {route_id:'N2',suitability:.5,disposition:'retain',reason:'alternative',evidence_ids:[]}],reason:'choose observed workflow',evidence_ids:[]});
  return c;
}
function act(c,actions=['pyautogui.click(1, 1)']) {
  c.propose({actions,description:'Inspect current saved document',inspectionAction:actions[0]!=='WAIT'});c.observe({base64:png});
}
function audit(c) {
  c.context('critic','audit');c.apply('critic',{decision:'supported',target:'report.txt',
    requested_effect:'saved document',observed_effect:'reopened saved document',equivalent:true,unverified:[],
    reason:'raw inspection fixture',frame_ids:[c.state.current]},'audit');
}
function review(c,check='K1_1',evidence=c.state.recent.at(-1)) {
  c.context('critic','review');return {decision:'accept',assessments:c.state.obligations.map(o=>({
    id:o.id,status:'met',frame_ids:[c.state.current],basis:'visible_result',reason:'current reopened document',
    check_ids:[check],evidence_ids:[evidence]}))};
}
function completeCheck(c,decision='complete') {
  c.context('critic','check');c.apply('critic',{check_id:c.verification.active().id,decision,
    reason:'inspection result',evidence_ids:[c.state.recent.at(-1)],frame_ids:[c.state.current],
    next_step:'Inspect next dialog state'},'check');
}
test('planner protocol failure never switches using a ready route old score or clears pending failure',()=>{
  const c=setup();act(c);act(c);
  c.context('monitor');c.apply('monitor',{verdict:'stalled',reason:'unchanged document',evidence_ids:['E1','E2'],memories:[]});
  const active=c.planner.state.active,pending=structuredClone(c.planner.state.pending);
  c.roleError('planner','unknown evidence ID');
  assert.equal(c.planner.state.active,active);assert.equal(c.planner.state.switches,0);
  assert.deepEqual(c.planner.state.pending,pending);
  assert.equal(c.state.events.filter(e=>e.type==='semantic_route_switched').length,0);
});
test('wrong target cannot count as progress; valid contradiction forces newly evaluated direction and remains a goal issue',()=>{
  const c=setup({routeFeedback:true});act(c);c.planner.queue('route_window');c.context('planner');
  const answer={new_routes:[{id:'N1',hypothesis:'correct category',mechanism:'category navigation',target:'report.txt',
    steps:['select exact document','inspect'],progress_signal:'right identity',abandon_when:'wrong identity',evidence_ids:['E1']}],
    evaluations:c.planner.state.routes.map(r=>({route_id:r.id,suitability:.1,disposition:'retain',reason:'wrong target',evidence_ids:['E1']})).concat(
      {route_id:'N1',suitability:.9,disposition:'retain',reason:'correct identity path',evidence_ids:['E1']}),
    reason:'old target contradicted',evidence_ids:['E1'],contrast:{dimension:'mechanism',reason:'verify target through another workflow'},
    diagnosis:{alternatives:[{hypothesis:'wrong document selected',check:'inspect exact title',difference:'target identity',evidence_ids:['E1']}]},
    route_feedback:{route_id:'D1',outcome:'progress',reason:'sort changed but target wrong',evidence_ids:['E1'],
      checks:[{goal_id:'G0',status:'contradicted',reason:'wrong target visible'}]}};
  const before=c.snapshot();
  const missingTask=structuredClone(answer);missingTask.route_feedback.checks[0].goal_id='G1';
  assert.throws(()=>c.apply('planner',missingTask),/original task G0/);assert.deepEqual(c.snapshot(),before);
  assert.throws(()=>c.apply('planner',answer),/contradicted target/);assert.deepEqual(c.snapshot(),before);
  answer.route_feedback.outcome='contradicted';c.apply('planner',answer);
  assert.equal(c.planner.state.active,'D3');assert.equal(c.state.goalIssues.G0.status,'contradicted');
  assert.equal(c.state.events.filter(e=>e.type==='route_goal_feedback').length,1);
});
test('active acceptance requires executed check evidence; waiting, old E IDs and invented K IDs cannot close goals',()=>{
  const c=setup({activeVerification:true});act(c);
  c.context('critic','verify');c.apply('critic',{checks:[{goal_ids:['G0','G1'],instruction:'Reopen report.txt in GUI',expected:'correct saved content'}]},'verify');
  audit(c);assert.throws(()=>c.apply('critic',review(c,'K1_1','E1'),'review'),/has not completed/);
  assert.equal(c.propose({actions:['DONE']}).allowed,false);
  act(c,['WAIT']);assert.equal(c.verification.state.phase,'verifying');
  act(c);assert.equal(c.verification.state.phase,'verifying');completeCheck(c);
  assert.equal(c.verification.state.phase,'review_ready');audit(c);
  assert.throws(()=>c.apply('critic',review(c,'K1_1','E1'),'review'),/executed evidence/);
  assert.throws(()=>c.apply('critic',review(c,'K999','E3'),'review'),/cover the assessed/);
  c.apply('critic',review(c),'review');assert.equal(c.propose({actions:['DONE']}).allowed,true);
  act(c);assert.equal(c.propose({actions:['DONE']}).allowed,false);
});
test('verification coverage is atomic, and checkpoint preserves live checks without accepting a legacy snapshot',()=>{
  const c=setup({activeVerification:true});c.context('critic','verify');const before=c.snapshot();
  assert.throws(()=>c.apply('critic',{checks:[{goal_ids:['G0'],instruction:'inspect',expected:'saved'}]},'verify'),/every public goal/);
  assert.deepEqual(c.snapshot(),before);
  c.apply('critic',{checks:[{goal_ids:['G0','G1'],instruction:'inspect title',expected:'saved file'}]},'verify');
  const copy=new SUZController({taskId:'upgrade',instruction:'Save report.txt',activeVerification:true,state:c.snapshot()});
  copy.restoreFrames(c.state.frames.map(f=>({...f,base64:png})));
  assert.deepEqual(copy.verification.view(),c.verification.view());
  assert.throws(()=>new SUZController({taskId:'upgrade',instruction:'Save report.txt',activeVerification:true,state:{...c.snapshot(),version:2}}),/incompatible/);
});

test('separate checks retain their actual evidence across longer GUI inspections',()=>{
  const c=setup({activeVerification:true});act(c);
  c.context('critic','verify');c.apply('critic',{checks:[
    {goal_ids:['G1'],instruction:'Inspect saved file name',expected:'report.txt'},
    {goal_ids:['G0'],instruction:'Inspect persisted content in reopened file',expected:'full task satisfied'}]},'verify');
  act(c);completeCheck(c);
  assert.equal(c.verification.active().id,'K1_2');
  for(let i=0;i<5;i++)act(c);
  completeCheck(c);audit(c);
  const context=c.context('critic','review').payload;
  assert.ok(context.evidence.E2,'earlier completed check remains available to final reviewer');
  const value={decision:'accept',assessments:[
    {id:'G0',status:'met',frame_ids:[c.state.current],basis:'visible_result',reason:'reopened persisted content',check_ids:['K1_2'],evidence_ids:['E7']},
    {id:'G1',status:'met',frame_ids:[c.state.current],basis:'visible_result',reason:'same file still open; earlier name inspection',check_ids:['K1_1'],evidence_ids:['E2']}]};
  c.apply('critic',value,'review');assert.equal(c.propose({actions:['DONE']}).allowed,true);
});
