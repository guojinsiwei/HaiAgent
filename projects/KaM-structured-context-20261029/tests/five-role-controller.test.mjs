import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {PROMPTS} from '../src/prompts.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const png='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const create=()=>{const c=new SUZController({taskId:'sem',instruction:'Save report.txt'});c.observe({base64:png});return c;};
function convert(c,ctx=c.context('converter')) {
  const ids=Object.keys(ctx.payload.evidence);
  const answer={current_state:{frame_id:ctx.payload.frame_id,app:'Editor',surface:'Save dialog',
    visible_facts:['Filename field empty'],unknowns:['File persistence unverified']},
    transitions:ids.map(id=>({evidence_id:id,before_frame_id:ctx.payload.evidence[id].frame_ids[0],
      after_frame_id:ctx.payload.evidence[id].frame_ids[1],operation:'Click Save',observed_changes:[],
      unchanged:['Dialog visible'],unknowns:['Save effect unverified']})),
    segments:ids.length?[{summary:'Repeated interaction with the Save dialog',evidence_ids:ids}]:[]};
  c.apply('converter',answer);return answer;
}
function act(c,n=0) {
  c.propose({actions:[`pyautogui.click(${n}, 1)`],description:'Click Save'});
  c.observe({base64:png});
}
function route(c) {
  c.context('planner');c.apply('planner',{task_model:{problem:'save',environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Use toolbar',mechanism:'Toolbar save',target:'document',
      steps:['click Save','inspect document title'],progress_signal:'saved title',abandon_when:'no response',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.8,disposition:'retain',reason:'visible button',evidence_ids:[]}],
    reason:'toolbar available',evidence_ids:[]});
}
test('five callable roles, narrow converter inputs and independent critic audit',()=>{
  const c=create();assert.equal(PROMPTS.advisor,undefined);
  for(const role of ['advisor','critic_audit'])assert.throws(()=>c.context(role),/unknown role/);
  const ctx=c.context('converter');
  for(const key of ['planner','diagnosis','memory','obligations','review'])assert.equal(key in ctx.payload,false);
  assert.equal(c.schedule().converter,true);convert(c,ctx);
  assert.equal(c.schedule().converter,false);
  assert.equal(c.memory.state.items.length,0);
  for(const role of ['planner','monitor','solver'])assert.deepEqual(c.context(role).payload.semantic_trace,c.semanticView());
  assert.equal('semantic_trace' in c.context('critic','audit').payload,false);
  assert.equal(c.context('critic','audit').images[0].id,'F0');
});
test('conversion batches preserve failed backlog and expose incomplete history',()=>{
  const c=create();convert(c);for(let i=1;i<=6;i++)act(c,i);
  const ctx=c.context('converter');assert.deepEqual(Object.keys(ctx.payload.evidence),['E1','E2','E3','E4']);
  assert.equal(ctx.payload.batch.remaining,2);convert(c,ctx);
  assert.equal(c.semanticView().pending_count,2);assert.equal(c.semanticView().history_complete,false);
  assert.equal(c.schedule().converter,false);
  act(c,7);const next=c.context('converter');
  assert.deepEqual(Object.keys(next.payload.evidence),['E5','E6','E7']);convert(c,next);
  assert.equal(c.semanticView().pending_count,0);assert.equal(c.semanticView().history_complete,true);
  assert.equal(c.semantic.state.records.length,7);
});
test('converter failure stays visible and cannot create progress or force replan',()=>{
  const c=create();route(c);convert(c);act(c,1);
  const before=JSON.stringify(c.planner.state),ctx=c.context('converter');
  assert.throws(()=>c.apply('converter',{verdict:'progress'}));
  assert.equal(JSON.stringify(c.planner.state),before);
  c.roleError('converter','invalid response');assert.equal(c.schedule().converter,false);
  assert.equal(c.semanticView().pending_count,1);
  assert.equal(c.semanticView().status,'stale');
  assert.notEqual(c.semanticView().current?.frame_id,c.state.current);
  assert.equal(c.context('solver').images[0].id,c.state.current);
  act(c,2);assert.equal(c.schedule().converter,true);
  convert(c);assert.equal(c.semanticView().pending_count,0);
  assert.equal(c.planner.state.pending,null);assert.equal(c.memory.state.items.length,0);
});
test('a conversion with old context cannot be applied to a new frame',()=>{
  const c=create(),ctx=c.context('converter');act(c,1);
  assert.throws(()=>convert(c,ctx),/stale/);
  assert.equal(c.semantic.state.current,null);
  convert(c);assert.equal(c.semanticView().pending_count,0);
});
test('planner owns diagnosis only on anomaly triggers and still must change route',()=>{
  const c=create();route(c);act(c,1);act(c,2);
  c.context('monitor');c.apply('monitor',{verdict:'stalled',reason:'no visible saving',evidence_ids:['E1','E2'],memories:[]});
  assert.equal(c.context('planner').payload.diagnosis_required,true);
  const answer={new_routes:[{id:'N1',hypothesis:'Use menu',mechanism:'File Save As',target:'document',
    steps:['open File menu','save and inspect'],progress_signal:'filename visible',abandon_when:'no dialog',evidence_ids:['E2']}],
    evaluations:[{route_id:'D1',suitability:.1,disposition:'retain',reason:'failed',evidence_ids:['E1','E2']},
      {route_id:'N1',suitability:.9,disposition:'retain',reason:'alternate UI workflow',evidence_ids:['E2']}],
    reason:'toolbar did not respond',evidence_ids:['E1','E2'],contrast:{dimension:'mechanism',reason:'toolbar to File menu'}};
  const before=c.snapshot();assert.throws(()=>c.apply('planner',answer),/diagnosis/);
  assert.deepEqual(c.snapshot(),before);
  answer.diagnosis={alternatives:[{hypothesis:'toolbar Save unavailable',check:'inspect File menu',
    difference:'use menu instead of disabled toolbar',evidence_ids:['E2']}]};
  answer.evaluations[0].suitability=1;
  c.apply('planner',answer);
  assert.equal(c.planner.state.active,'D2');assert.equal(c.planner.state.switches,1);
  assert.equal(c.state.diagnosis.frame_id,'F2');
  assert.equal(c.state.diagnosis.source_route,'D1');assert.equal(c.state.diagnosis.selected_route,'D2');
  assert.equal(c.state.events.filter(e=>e.type==='planner_diagnosis').length,1);
  c.planner.queue('route_window');assert.equal(c.context('planner').payload.diagnosis_required,false);
  c.apply('planner',{new_routes:[],evaluations:[{route_id:'D1',suitability:.1,disposition:'retain',reason:'old',evidence_ids:[]},
    {route_id:'D2',suitability:.9,disposition:'retain',reason:'continue',evidence_ids:[]}],reason:'working',evidence_ids:[]});
  assert.equal(c.planner.state.active,'D2');assert.equal(c.planner.state.switches,1);
});
test('semantic snapshots restore task-local history and reject legacy controller versions',()=>{
  const c=create();convert(c);act(c,1);convert(c);
  const snapshot=c.snapshot(),d=new SUZController({taskId:'sem',instruction:'Save report.txt',state:snapshot});
  d.restoreFrames(c.state.frames.map(f=>({...f,base64:png})));
  assert.deepEqual(d.semanticView(),c.semanticView());
  assert.deepEqual(d.context('solver').payload.semantic_trace,c.context('solver').payload.semantic_trace);
  assert.throws(()=>new SUZController({taskId:'sem',instruction:'Save report.txt',state:{...snapshot,version:1}}),/incompatible/);
});
