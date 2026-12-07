import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function setup() {
  const c=new SUZController({taskId:'v05',instruction:'Save report.txt',adaptiveRecovery:true,
    activeVerification:true,routeFeedback:true,monitorEvery:4});
  c.observe({base64:png});c.context('critic','plan');
  c.apply('critic',{obligations:[{id:'G1',quote:'report.txt',predicate:'saved exact document'}]},'plan');
  c.context('planner');c.apply('planner',{
    task_model:{problem:'save report',environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'editor save works',mechanism:'edit then save',target:'report.txt',
      steps:['edit','save and inspect'],progress_signal:'saved requested content',abandon_when:'wrong document',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'direct',evidence_ids:[]}],reason:'use editor',evidence_ids:[]});
  return c;
}
function act(c) {c.propose({actions:['pyautogui.hotkey("ctrl","s")'],description:'save actual document',inspectionAction:true});c.observe({base64:png});}

test('one authentic observation covers distinct checks without artificial extra GUI actions',()=>{
  const c=setup();act(c);c.context('critic','verify');c.apply('critic',{checks:[
    {goal_ids:['G0'],instruction:'inspect complete task',expected:'correct saved content'},
    {goal_ids:['G1'],instruction:'inspect exact file name',expected:'report.txt'}]},'verify');
  for(const check of c.verification.state.checks) {
    c.context('critic','check');c.apply('critic',{check_id:check.id,decision:'complete',reason:'actual current screenshot supports this goal',
      frame_ids:['F1'],evidence_ids:['E1']},'check');
  }
  assert.equal(c.verification.state.phase,'review_ready');
  c.context('critic','audit');c.apply('critic',{decision:'supported',target:'report.txt',requested_effect:'saved report',
    observed_effect:'saved intended report visible',equivalent:true,unverified:[],reason:'raw screenshot',frame_ids:['F1']},'audit');
  c.context('critic','review');c.apply('critic',{decision:'accept',assessments:c.state.obligations.map((g,i)=>({
    id:g.id,status:'met',reason:'current real screenshot',basis:'visible_result',frame_ids:['F1'],
    check_ids:[`K1_${i+1}`],evidence_ids:['E1']}))},'review');
  assert.equal(c.propose({actions:['DONE']}).allowed,true);
  assert.equal(c.state.transitions.length,1);
});

test('sharing evidence never authorizes invented references or absent-goal coverage',()=>{
  const c=setup();act(c);c.context('critic','verify');c.apply('critic',{checks:[
    {goal_ids:['G0','G1'],instruction:'inspect report',expected:'saved report'}]},'verify');
  c.context('critic','check');assert.throws(()=>c.apply('critic',{check_id:'K1_1',decision:'complete',reason:'invented',
    frame_ids:['F1'],evidence_ids:['E999']},'check'),/evidence/);
  assert.equal(c.propose({actions:['DONE']}).allowed,false);
});

test('protocol recovery preserves checks and evidence without granting acceptance',()=>{
  const c=setup();act(c);c.context('critic','verify');c.apply('critic',{checks:[
    {goal_ids:['G0','G1'],instruction:'inspect report',expected:'saved report'}]},'verify');
  const before=structuredClone(c.verification.state);
  c.recover('verification_protocol','repair citation fields');
  assert.deepEqual(c.verification.state,before);
  assert.equal(c.state.halted,null);assert.equal(c.propose({actions:['DONE']}).allowed,false);
});

test('partial progress and explicit unfinished goals do not force a macro switch',()=>{
  const c=setup();act(c);c.planner.queue('route_window');c.context('planner');
  c.apply('planner',{new_routes:[],evaluations:[{route_id:'D1',suitability:.9,disposition:'retain',reason:'fields advancing',evidence_ids:['E1']}],
    reason:'continue useful route',evidence_ids:['E1'],route_feedback:{route_id:'D1',outcome:'progress',
      reason:'field entry advanced; final result still absent',evidence_ids:['E1'],checks:[{goal_id:'G0',status:'unknown',reason:'not saved yet'}]}});
  assert.equal(c.planner.state.active,'D1');assert.equal(c.planner.state.switches,0);
  assert.equal(c.planner.state.routes.length,1);
});

test('actual route refutation requires explicit evidence and cannot be inferred from a pending goal',()=>{
  const c=setup();act(c);c.context('planner');
  assert.throws(()=>c.validateRouteFeedback({route_id:'D1',outcome:'contradicted',reason:'not saved',evidence_ids:['E1'],
    checks:[{goal_id:'G0',status:'unknown',reason:'unfinished'}]}),/refuted premise/);
});

test('latest failed click remains actionable even if its batch contains useful earlier work',()=>{
  const c=setup();act(c);c.context('monitor');c.apply('monitor',{verdict:'progress',reason:'text entry advanced',evidence_ids:['E1'],memories:[],
    latest_action:{evidence_id:'E1',outcome:'ineffective',reason:'submission button below viewport',next_step:'Scroll and visually locate the submit button before retry'}});
  const payload=c.context('solver').payload;
  assert.equal(payload.recovery_items.length,1);
  assert.match(payload.recovery_items[0].next_step,/Scroll/);
  assert.equal(c.state.feedback.at(-1).latest_action.outcome,'ineffective');
});

test('failed goal decomposition retains the full original goal and still requires review',()=>{
  const c=new SUZController({taskId:'contract',instruction:'Save exact report.txt',adaptiveRecovery:true,activeVerification:true});
  c.observe({base64:png});c.recover('contract','bad schema');
  assert.equal(c.state.contractReady,true);assert.equal(c.state.obligations[0].predicate,'Save exact report.txt');
  assert.equal(c.propose({actions:['DONE']}).allowed,false);
});
