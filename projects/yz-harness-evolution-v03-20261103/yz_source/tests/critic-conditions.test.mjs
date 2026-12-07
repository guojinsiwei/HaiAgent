import test from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {CRITIC_CONDITION_RULES} from '../src/critic-conditions.mjs';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const goal=(id,quote,predicate)=>({id,quote,predicate,evidence_requirement:predicate,
  temporal_scope:'final_state',evidence_type:'visual'});
function observe(c,command='pyautogui.click(1,1)') {
  c.propose({actions:[command],description:'inspect visible task conditions',inspectionAction:true,readOnly:true});
  c.observe({base64:png,receipt:{status:'success',publicMessage:'raw observation only'}});
}
function verify(c) {
  const count=c.state.transitions.length;
  const context=c.context('critic','verify');
  assert.ok(context.system.includes(CRITIC_CONDITION_RULES));
  c.apply('critic',{checks:[{goal_ids:c.state.obligations.map(x=>x.id),
    instruction:'Inspect the relevant task conditions together',expected:'Each required condition has visible support'}]},'verify');
  const verdict=c.context('critic','verdict');
  assert.ok(verdict.system.includes(CRITIC_CONDITION_RULES));
  assert.equal(c.state.transitions.length,count);
  assert.equal(c.verification.state.checks.length,1);
}
function setup(instruction,goals) {
  const c=new SUZController({taskId:'conditions',instruction,hldCritic:true,activeVerification:true,
    adaptiveRecovery:true,reliableEvidence:true,plannerContract:true});
  c.observe({base64:png});c.context('planner','contract');c.apply('planner',{obligations:goals},'contract');
  observe(c);verify(c);return c;
}
function answer(c,unknown=[]) {
  const frame=c.state.current,e=c.state.recent.at(-1),check=c.verification.state.checks[0].id;
  return {decision:unknown.length?'insufficient':'accept',
    task_audit:{decision:unknown.length?'inspect':'supported',target:'visible requested object',
      requested_effect:c.instruction,observed_effect:'fixture raw evidence',equivalent:!unknown.length,
      unverified:unknown.map(id=>`Condition ${id} lacks scope evidence`),frame_ids:[frame],
      reason:'Fixture model maps each required condition to raw evidence',next_step:'Inspect the missing scope'},
    assessments:c.state.obligations.map(g=>({id:g.id,status:unknown.includes(g.id)||unknown.length&&g.id==='G0'?'unknown':'met',
      basis:g.id==='G0'?'goal_coverage':'visible_result',frame_ids:[frame],evidence_ids:[e],check_ids:[check],
      reason:unknown.includes(g.id)?'Price is visible but the requested category scope is not established':`${g.predicate}: raw ${frame}/${e}`,
      next_step:'Inspect the required category breadcrumb'}))};
}

test('condition guidance reaches every Critic stage once and leaves other roles untouched',()=>{
  const c=setup('Open women shoes under $25',[
    goal('G1','women shoes','requested audience and category'),goal('G2','under $25','price bound')]);
  for(const stage of ['verify','check','audit','review','verdict']) {
    const ctx=c.context('critic',stage);
    assert.equal(ctx.system.split('Critical-condition review:').length-1,1);
    assert.equal(ctx.payload.original_task,c.instruction);
  }
  for(const role of ['solver','planner','monitor','converter'])
    assert.equal(c.context(role).system.includes(CRITIC_CONDITION_RULES),false);
  assert.equal(c.state.transitions.length,1);
});

test('price support cannot close a reported unknown audience/category condition',()=>{
  const c=setup('Open women shoes under $25',[
    goal('G1','women shoes','requested audience and category'),goal('G2','under $25','price bound')]);
  const v=answer(c,['G1']);c.apply('critic',v,'verdict');
  assert.equal(c.state.review.accepted,false);
  assert.equal(c.state.goalEvidence.G1,undefined);
  assert.ok(c.state.goalEvidence.G2);
  assert.equal(c.propose({actions:['DONE']}).allowed,false);
  assert.equal(c.state.transitions.length,1);
});

test('accept still rejects a declared missing conjunct without committing an assessment',()=>{
  const c=setup('Open women shoes under $25',[
    goal('G1','women shoes','requested audience and category'),goal('G2','under $25','price bound')]);
  const v=answer(c,['G1']);v.decision='accept';const before=c.snapshot();
  assert.throws(()=>c.apply('critic',v,'verdict'));
  assert.deepEqual(c.snapshot(),before);
});

test('unverified collection coverage stays open while already complete evidence needs only one check',()=>{
  const instruction='List all matching jackets and their minimum price';
  const goals=[goal('G1','all matching jackets','coverage of the complete relevant set'),
    goal('G2','minimum price','minimum over that set')];
  const partial=setup(instruction,goals);partial.apply('critic',answer(partial,['G1','G2']),'verdict');
  assert.equal(partial.propose({actions:['DONE']}).allowed,false);
  const complete=setup(instruction,goals);complete.apply('critic',answer(complete),'verdict');
  assert.equal(complete.propose({actions:['DONE']}).allowed,true);
  assert.equal(complete.verification.state.checks.length,1);
  assert.equal(complete.state.transitions.length,1);
});

test('a previously unresolved relevant condition can close on a later real observation',()=>{
  const c=setup('Open women shoes under $25',[
    goal('G1','women shoes','requested audience and category'),goal('G2','under $25','price bound')]);
  c.apply('critic',answer(c,['G1']),'verdict');
  observe(c,'pyautogui.scroll(2)');verify(c);
  c.apply('critic',answer(c),'verdict');
  assert.equal(c.propose({actions:['DONE']}).allowed,true);
});

test('rules cover scope and identity without requiring exact labels or unresolved unrelated unknowns',()=>{
  assert.match(CRITIC_CONDITION_RULES,/do not demand literal spelling equality/);
  assert.match(CRITIC_CONDITION_RULES,/Unrelated unknowns are not blockers/);
  assert.match(CRITIC_CONDITION_RULES,/unsorted first page/);
  assert.match(CRITIC_CONDITION_RULES,/Add no mandatory fields/);
  assert.match(CRITIC_CONDITION_RULES,/do not schedule a separate model call per condition/);
});
