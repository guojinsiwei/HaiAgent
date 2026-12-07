import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {reviewKey} from '../src/hld-critic.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function act(c,cmd='pyautogui.click(1,1)',status='unknown') {
  c.propose({actions:[cmd],description:'inspect GUI',inspectionAction:!['WAIT','pyautogui.sleep(1)','pyperclip.copy("draft")'].includes(cmd)});
  c.observe({base64:png,receipt:{status,publicMessage:'test receipt'}});
}
function setup(command='pyautogui.click(1,1)',status='unknown') {
  const c=new SUZController({taskId:'hld-gui',instruction:'Save report.txt',hldCritic:true,
    adaptiveRecovery:true,activeVerification:true});
  c.observe({base64:png});c.context('critic','plan');
  c.apply('critic',{obligations:[{id:'G1',quote:'report.txt',predicate:'saved exact document'}]},'plan');
  act(c,command,status);c.context('critic','verify');c.apply('critic',{checks:[
    {goal_ids:['G0','G1'],instruction:'inspect exact saved document',expected:'report.txt visible and saved'}]},'verify');
  c.context('critic','verdict');return c;
}
function verdict(c) {return {decision:'accept',task_audit:{decision:'supported',target:'report.txt',requested_effect:'save report.txt',
  observed_effect:'saved report.txt visible',equivalent:true,unverified:[],frame_ids:[c.state.current],reason:'fixture visual comparison'},
  assessments:c.state.obligations.map(o=>({id:o.id,status:'met',basis:'visible_result',frame_ids:[c.state.current],
    check_ids:['K1_1'],evidence_ids:['E1'],reason:'fixture visible result'}))};}

test('single HLD verdict closes every evidenced goal without separate check/audit calls',()=>{
  const c=setup();c.apply('critic',verdict(c),'verdict');
  assert.equal(c.propose({actions:['DONE']}).allowed,true);
  assert.equal(c.state.transitions.length,1);
  assert.equal(c.state.completionAudit.independent_model_call,false);
  assert.equal(c.verification.state.checks[0].status,'observed');
});
test('invalid or incomplete verdict never partly mutates acceptance state',()=>{
  for(const mutate of [a=>a.assessments.pop(),a=>a.assessments[1].evidence_ids=['E999'],
    a=>a.assessments[1].check_ids=['K999'],a=>a.assessments[1].frame_ids=['F0'],
    a=>a.task_audit.unverified=['persistence'],a=>a.task_audit.equivalent=false]) {
    const c=setup();const before=c.snapshot(),a=verdict(c);mutate(a);
    assert.throws(()=>c.apply('critic',a,'verdict'));
    assert.deepEqual(c.snapshot(),before);
  }
});
test('WAIT and failed GUI execution cannot be promoted to passing evidence',()=>{
  for(const [cmd,status] of [['WAIT','unknown'],['pyautogui.sleep(1)','unknown'],['pyperclip.copy("draft")','unknown'],['pyautogui.click(1,1)','failure']]) {
    const c=setup(cmd,status);assert.deepEqual(c.verification.state.checks[0].evidence_ids,[]);
    assert.throws(()=>c.apply('critic',verdict(c),'verdict'));
    assert.equal(c.propose({actions:['DONE']}).allowed,false);
  }
});
test('explicit unresolved target releases Planner and preserves met-goal evidence',()=>{
  const c=setup(),a=verdict(c);a.decision='revise';a.assessments[1].status='unmet';a.assessments[1].next_step='Select report.txt';
  c.apply('critic',a,'verdict');
  assert.equal(c.propose({actions:['DONE']}).allowed,false);
  assert.equal(c.schedule().plan,true);
  assert.deepEqual(c.verification.state.checks[0].evidence_ids,['E1']);
  assert.equal(c.state.review.assessments[0].status,'met');
});
test('protocol circuit releases control, retains checks and survives restore',()=>{
  const c=setup();const before=structuredClone(c.verification.state.checks);
  c.releaseCritic('protocol','invalid verdict twice');
  assert.equal(c.schedule().plan,true);assert.equal(c.state.halted,null);
  assert.deepEqual(c.verification.state.checks,before);
  const restored=new SUZController({taskId:c.taskId,instruction:c.instruction,state:c.snapshot(),
    hldCritic:true,activeVerification:true,adaptiveRecovery:true});
  assert.ok(restored.state.criticControl.blocked[reviewKey(restored.state)]);
});
test('frame IDs, waiting and repeated identical clicks cannot reopen a failed review',()=>{
  const c=setup();c.releaseCritic('protocol','bad schema');const key=reviewKey(c.state);
  act(c,'WAIT');assert.equal(reviewKey(c.state),key);
  act(c);assert.equal(reviewKey(c.state),key);
  c.context('critic','verify');assert.throws(()=>c.apply('critic',{checks:[]},'verify'),/circuit/);
  act(c,'pyautogui.hotkey("ctrl","o")');assert.notEqual(reviewKey(c.state),key);
});
test('valid receipt cannot close an unrelated goal and stale verdict cannot submit',()=>{
  const c=setup();c.verification.state.checks[0].goal_ids=['G0'];
  assert.throws(()=>c.apply('critic',verdict(c),'verdict'),/cover/);
  const d=setup(),a=verdict(d);act(d);
  assert.throws(()=>d.apply('critic',a,'verdict'),/stale/);
  assert.equal(d.propose({actions:['DONE']}).allowed,false);
});
