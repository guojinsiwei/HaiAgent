import {test} from 'node:test';
import assert from 'node:assert/strict';
import {GUIContext,contextLimits,reserveMemories,solverContext} from '../src/gui-context.mjs';
import {StructuredContext} from '../frozen-hld-v8/src/structured-context.mjs';
import {SUZController} from '../src/controller.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const instruction='Save the document as report.txt';
function setup(extra={}) {
  const c=new SUZController({taskId:'context-test',instruction,structuredContext:true,...extra});
  c.observe({base64});return c;
}
function plan(c,reviews) {
  c.context('planner');
  c.apply('planner',{task_model:{problem:instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use Save As dialog',mechanism:'Menu Save As workflow',target:'editor',
      steps:['open save','inspect saved file'],progress_signal:'saved filename visible',abandon_when:'dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:0.9,disposition:'retain',reason:'inspect editor',evidence_ids:[]}],
    evidence_ids:[],reason:'visible editor',...(reviews?{memory_review:reviews}:{})});
}
function act(c) {c.propose({actions:['pyautogui.click(20, 20)'],description:'Save report document'});
  c.observe({base64,receipt:{status:'success',publicMessage:'GUI dispatched'}});}
function convert(c) {
  const ctx=c.context('converter'),e=ctx.payload.evidence;
  c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'report.txt',
    visible_facts:['Save dialog visible'],unknowns:['Persistence unverified']},
    transitions:Object.entries(e).map(([id,r])=>({evidence_id:id,before_frame_id:r.frame_ids[0],after_frame_id:r.frame_ids[1],
      operation:'Inspect save dialog',observed_changes:['Save dialog visible'],unchanged:[],unknowns:['Persistence unverified']})),
    segments:Object.keys(e).map(id=>({summary:'report dialog inspected',evidence_ids:[id]}))});
}
function memory(id='M1',extra={}) {return {id,kind:'finding',conclusion:'Save report via menu',condition:'Only in editor Save dialog',
  operation:'Save As',next_step:'Check filename',targets:[],evidence_ids:['E1'],applicability:'historical_recheck_required',
  status:'evidence_linked_model_claim_not_verified',...extra};}
test('whole memory records survive working-region pressure; source/archive are unchanged',()=>{
  const limits=contextLimits(),m=memory(),sel=reserveMemories([m],limits.memoryChars);
  const p={original_task:instruction,obligations:[{id:'G0',quote:instruction}],memory:[],
    planner:{active_route:{id:'D1',steps:['save','inspect']},full_ref:'old CLI tool'},
    retained_routes:[{huge:'x'.repeat(40000)}],visual:{transitions:[]},frame_id:'F1',
    evidence:{E1:{id:'E1',frame_ids:['F0','F1']}},latest_transition_id:'E1',
    feedback:Array.from({length:30},()=>({reason:'x'.repeat(1000)})),
    semantic_trace:{records:Array.from({length:20},()=>({text:'y'.repeat(2000)}))},
    recovery_items:[{evidence_id:'E1',next_step:'Inspect title'}],verification:{active_check:{id:'K1'}}};
  const archive={facts:[{text:'z'.repeat(50000)}],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]};
  const saved=structuredClone({p,archive});
  const out=solverContext(p,archive,sel,limits);
  assert.deepEqual(out.memory,[m]);assert.ok(JSON.stringify(out).length<=limits.maxChars);
  assert.equal(out.context_management.soft_overflow,false);assert.equal(out.memory_budget.reserved_chars,8000);
  assert.equal(out.recovery_items[0].next_step,'Inspect title');assert.equal(out.verification.active_check.id,'K1');
  assert.deepEqual(out.obligations,p.obligations);assert.equal(out.original_task,instruction);
  assert.deepEqual({p,archive},saved);assert.ok(out.context_management.omitted.facts);
});
test('oversized memory condition is never clipped into an unconditional instruction',()=>{
  const huge=memory('M1',{condition:'Do not repeat if '+ 'Q'.repeat(9000)}),small=memory('M2');
  const selected=reserveMemories([huge,small],8000);
  assert.deepEqual(selected.omitted,['M1']);assert.deepEqual(selected.shown,[small]);
  assert.ok(huge.condition.length>9000);assert.ok(selected.usedChars<=8000);
});
test('mandatory long task causes reported soft overflow, never truncation or task stop',()=>{
  const p={original_task:'Exact request '.repeat(4000),obligations:[{id:'G0',predicate:'preserve all data'}],
    planner:{},visual:{transitions:[]},evidence:{},memory:[]};
  const result=solverContext(p,{facts:[],unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]},
    reserveMemories([memory()],8000),contextLimits());
  assert.equal(result.original_task,p.original_task);assert.deepEqual(result.obligations,p.obligations);
  assert.equal(result.context_management.soft_overflow,true);assert.equal(result.memory.length,1);
  assert.throws(()=>contextLimits({maxChars:10000,memoryChars:8000}),/working region/);
});
test('GUI archive uses HLD evidence admission, rejects fabricated references atomically',()=>{
  const c=new GUIContext('T');assert.ok(c.context instanceof StructuredContext);
  c.context.update({facts:[{text:'historical report',evidence_ids:['E1']}]},{E1:{id:'E1'}});
  const before=c.snapshot();
  assert.throws(()=>c.context.update({facts:[{text:'invented',evidence_ids:['F0']}]},{F0:{id:'F0'}}),/real evidence/);
  assert.deepEqual(c.snapshot(),before);assert.throws(()=>new GUIContext('Other',before),/incompatible/);
});
test('real controller retains and retrieves early interpretations beyond the 96-record converter window',()=>{
  const c=setup();plan(c);
  for(let i=0;i<104;i++){act(c);convert(c);}
  const saved=c.snapshot();
  assert.equal(saved.semanticTrace.records.length,96);
  assert.equal(saved.guiContext.structured.facts.length,104);
  assert.equal(saved.guiContext.structured.facts[0].evidence_ids[0],'E1');
  // Distinct old content must be retrievable, not only the newest display window.
  c.guiContext.context.state.facts[0].text+=' unique-archive-key';
  const view=c.guiContext.view('unique-archive-key',c.state.current);
  assert.ok(view.facts.some(x=>x.evidence_ids.includes('E1')));
  assert.equal(view.facts.find(x=>x.evidence_ids.includes('E1')).current_frame_match,false);
  const restored=new SUZController({taskId:c.taskId,instruction,structuredContext:true,state:c.snapshot()});
  restored.restoreFrames(c.state.frames.map(f=>({...f,base64})));
  assert.deepEqual(restored.guiContext.snapshot(),c.guiContext.snapshot());
  const ctx=restored.context('solver');assert.equal(ctx.payload.context_management.mode,'hld_gui');
  assert.ok(ctx.payload.evidence.E104);assert.equal(restored.state.transitions.length,104);
});
test('actual recalled IDs match supplied IDs; route bindings retain priority even with changed query',()=>{
  const c=setup();plan(c);act(c);c.context('monitor');
  c.apply('monitor',{verdict:'uncertain',reason:'Inspect report save',evidence_ids:['E1'],memories:[
    {kind:'finding',conclusion:'Report Save menu available',condition:'Editor report dialog',operation:'Save',evidence_ids:['E1']},
    {kind:'finding',conclusion:'Save report unavailable under condition',condition:'X'.repeat(10000),evidence_ids:['E1']} ]});
  const original=structuredClone(c.memory.state);const good=c.memory.state.items[0].id;
  c.planner.active().memory_use=[{id:good,decision:'apply',reason:'verify dialog'}];
  const s=c.context('solver'),p=c.context('planner');
  assert.deepEqual(s.payload.memory.map(m=>m.id),[good]);assert.deepEqual(c.state.supplied.solver.memory_ids,[good]);
  assert.deepEqual(c.state.supplied.planner.memory_ids,p.payload.memory.map(m=>m.id));
  assert.equal(s.payload.memory_budget.omitted_ids.length,1);
  assert.equal(s.payload.memory_action_contract.route_bindings[0].id,good);
  assert.deepEqual(c.memory.state,original);assert.equal(s.payload.structured_context.analysis_and_conclusions.length,1);
});
test('Critic and initial Planner contract remain isolated from structured claims',()=>{
  const flags={activeVerification:true,adaptiveRecovery:true,hldCritic:true,plannerContract:true,reliableEvidence:true};
  const c=setup(flags);c.guiContext.context.state.facts.push({text:'SUBJECTIVE_SUCCESS',evidence_ids:['E1']});
  const contract=c.context('planner','contract');
  assert.equal(contract.payload.structured_context,undefined);
  for(const stage of ['verify','verdict']) {
    const ctx=c.context('critic',stage);assert.ok(!JSON.stringify(ctx).includes('SUBJECTIVE_SUCCESS'));
    assert.equal(ctx.payload.memory,undefined);assert.equal(ctx.payload.structured_context,undefined);
  }
});
test('disabled feature keeps historical context protocol unchanged',()=>{
  const c=setup({structuredContext:false});const ctx=c.context('solver');
  assert.equal(ctx.payload.context_management,undefined);assert.equal(ctx.payload.structured_context,undefined);
  assert.equal(c.snapshot().guiContext,undefined);
});
test('failed Converter does not hide all older actions: relevant archived transition is recalled',()=>{
  const c=setup();plan(c);
  c.propose({actions:["pyautogui.write('report.txt')"],description:'Save the document as report.txt'});
  c.observe({base64});
  for(let i=0;i<6;i++){c.propose({actions:['pyautogui.scroll(-1)'],description:'Scroll'});c.observe({base64});}
  c.roleError('converter','offline fixture unavailable');
  const out=c.context('solver');
  assert.ok(out.payload.evidence.E1);assert.ok(out.images.some(f=>f.id==='F1'));
  assert.equal(out.payload.semantic_trace.status,'unavailable');
  assert.equal(Object.keys(c.state.evidence).length,7);assert.equal(c.state.halted,null);
});
