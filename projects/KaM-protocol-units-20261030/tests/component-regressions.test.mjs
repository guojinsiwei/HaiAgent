import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';

function create(options={}) {
  const c=new SUZController({taskId:'component-regression',instruction:'Inspect desktop',...options});
  c.observe({base64:png});return c;
}
function act(c,n) {
  c.propose({actions:[`pyautogui.click(${n}, 1)`],description:'Inspect another control'});
  return c.observe({base64:png});
}
function convert(c) {
  const ctx=c.context('converter'),ids=Object.keys(ctx.payload.evidence);
  c.apply('converter',{current_state:{frame_id:ctx.payload.frame_id,app:'unknown',surface:'synthetic fixture',
    visible_facts:['A synthetic image is visible'],unknowns:['Application state is unknown']},
    transitions:ids.map(id=>({evidence_id:id,before_frame_id:ctx.payload.evidence[id].frame_ids[0],
      after_frame_id:ctx.payload.evidence[id].frame_ids[1],operation:'Scripted control click',
      observed_changes:[],unchanged:['Synthetic image'],unknowns:['Application effect is unknown']})),
    segments:ids.length?[{summary:'Scripted control interactions with unknown application effects',evidence_ids:ids}]:[]});
}
function initialRoute(c) {
  c.context('critic','plan');
  c.apply('critic',{obligations:[{id:'G1',quote:'desktop',predicate:'inspect desktop'}]},'plan');
  c.context('planner');
  c.apply('planner',{task_model:{problem:'inspect desktop',environment:'fixture',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'inspect controls',mechanism:'inspect visible controls',target:'desktop',
      steps:['inspect controls','verify result'],progress_signal:'relevant visible change',abandon_when:'no response',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'available controls',evidence_ids:[]}],
    reason:'fixture plan',evidence_ids:[]});
}

test('successful converter recovery removes active error from future prompts and preserves audit history',()=>{
  const c=create();c.context('converter');c.roleError('converter','F0 malformed converter response');
  assert.equal(c.context('converter').payload.previous_error.reason,'F0 malformed converter response');
  act(c,1);convert(c);act(c,2);
  assert.equal(c.context('converter').payload.previous_error,null);
  assert.equal(c.state.roleErrors.filter(e=>e.role==='converter').length,1);
  assert.equal(c.state.roleErrors[0].step,0);
  assert.equal(c.semantic.state.current.frame_id,'F1');
});

test('successful monitor recovery clears only its own active error',()=>{
  const c=create();act(c,1);
  c.context('monitor');c.roleError('monitor','invalid monitor verdict');
  c.context('converter');c.roleError('converter','unresolved converter schema');
  assert.equal(c.context('monitor').payload.previous_error.reason,'invalid monitor verdict');
  c.apply('monitor',{verdict:'uncertain',reason:'fixture effect unknown',evidence_ids:['E1'],memories:[]});
  assert.equal(c.context('monitor').payload.previous_error,null);
  assert.equal(c.context('converter').payload.previous_error.reason,'unresolved converter schema');
  assert.equal(c.state.roleErrors.length,2);
});

test('sparse monitoring drains conversion batches without forcing extra Planner calls',()=>{
  const c=create({monitorEvery:99,routeWindow:8});convert(c);initialRoute(c);
  const conversionFrames=['F0'],planningFrames=['F0'],batchSizes=[];
  for(let n=1;n<=24;n++) {
    const schedule=act(c,n);
    assert.equal(schedule.monitor,false);
    if(schedule.converter) {
      batchSizes.push(Object.keys(c.context('converter').payload.evidence).length);
      convert(c);conversionFrames.push(c.state.current);
    }
    const next=c.schedule();
    if(next.plan) {
      assert.equal(next.trigger,'route_window');
      const ctx=c.context('planner');
      assert.equal(ctx.payload.diagnosis_required,false);
      assert.equal(ctx.payload.semantic_trace.pending_count,0);
      c.apply('planner',{new_routes:[],evaluations:[{route_id:'D1',suitability:.8,disposition:'retain',
        reason:'continue productive route',evidence_ids:[`E${n}`]}],reason:'continue',evidence_ids:[`E${n}`]});
      planningFrames.push(c.state.current);
    }
    assert.ok(c.semanticView().pending_count<4);
  }
  assert.deepEqual(conversionFrames,['F0','F4','F8','F12','F16','F20','F24']);
  assert.deepEqual(batchSizes,[4,4,4,4,4,4]);
  assert.deepEqual(planningFrames,['F0','F8','F16','F24']);
  assert.equal(c.semantic.state.records.at(-1).evidence_id,'E24');
  assert.equal(c.semanticView().pending_count,0);
  assert.equal(c.planner.state.switches,0);
});

test('returning to an old interface recalls its semantic segment and original images without TaskMemory',()=>{
  const c=create();
  function namedConversion(name) {
    const ctx=c.context('converter'),ids=Object.keys(ctx.payload.evidence);
    c.apply('converter',{current_state:{frame_id:c.state.current,app:name,surface:name+' workspace',
      visible_facts:[name+' export panel'],unknowns:['Unverified persistence']},
      transitions:ids.map(id=>({evidence_id:id,before_frame_id:ctx.payload.evidence[id].frame_ids[0],
        after_frame_id:ctx.payload.evidence[id].frame_ids[1],operation:'Inspect '+name+' export control',
        observed_changes:[name+' export panel visible'],unchanged:[],unknowns:[]})),
      segments:ids.length?[{summary:name+' export control inspection',evidence_ids:ids}]:[]});
  }
  namedConversion('Pomegranate');
  for(let n=1;n<=15;n++) {act(c,n);namedConversion(n===1||n===15?'Pomegranate':'Cobalt');}
  assert.equal(c.memory.state.items.length,0);
  const ctx=c.context('planner');
  assert.ok(ctx.payload.semantic_trace.retrieved_segments.some(s=>s.evidence_ids.includes('E1')));
  assert.ok(ctx.payload.semantic_trace.records.some(r=>r.evidence_id==='E1'));
  assert.ok(ctx.payload.evidence.E1);
  assert.ok(ctx.images.some(f=>f.id==='F0'));assert.ok(ctx.images.some(f=>f.id==='F1'));
  assert.ok(ctx.payload.semantic_trace.retrieved_segments.length<=2);
  assert.equal(c.context('critic','audit').payload.semantic_trace,undefined);
  act(c,16); // stale Pomegranate description cannot drive content retrieval for a new screen
  assert.deepEqual(c.context('planner').payload.semantic_trace.retrieved_segments,[]);
});
