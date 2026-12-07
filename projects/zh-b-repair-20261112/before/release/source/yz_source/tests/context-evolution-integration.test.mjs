import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const instruction='Save the report document in the editor';
const config=mode=>({schema_version:1,min_samples:2,mode});
const options={taskId:'context-evolution-production-sequence',instruction,structuredContext:true,adaptiveRecovery:true};
function plan(c,reviews) {
  if(c.planner.active()) {
    // Synthetic setup requests a native periodic review; it does not emulate a real trace.
    c.planner.queue('route_window',c.state.recent.slice(-2));
    c.context('planner');
    c.apply('planner',{new_routes:[],evaluations:[{route_id:c.planner.active().id,suitability:.9,
      disposition:'retain',reason:'Inspect the existing report route',evidence_ids:[]}],
      evidence_ids:[],reason:'Retain the existing report route',...(reviews?{memory_review:reviews}:{})});
    return;
  }
  c.context('planner');
  c.apply('planner',{task_model:{problem:instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Save the report document in the editor',mechanism:'Inspect report save menu',target:'editor',
      steps:['inspect save menu','check report filename'],progress_signal:'report filename visible',abandon_when:'dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:0.9,disposition:'retain',reason:'inspect report',evidence_ids:[]}],
    evidence_ids:[],reason:'report editor visible',...(reviews?{memory_review:reviews}:{})});
}
function action(c) {
  c.propose({actions:[`pyautogui.click(${20+c.state.step}, 20)`],description:'Inspect report document editor'});
  c.observe({base64,receipt:{status:'unknown',publicMessage:'Environment returned a screenshot; execution success unverified'}});
}
function answer(c,outcome='ineffective',memories=[]) {
  const id=c.state.recent.at(-1);
  return {verdict:'uncertain',reason:'The inspected report state remains unverified',evidence_ids:[id],memories,
    latest_action:{evidence_id:id,outcome,reason:'Monitor comparison of supplied original observations',next_step:'Inspect a different report control'}};
}
function monitor(c,outcome='ineffective',memories=[]) {
  c.context('monitor');c.apply('monitor',answer(c,outcome,memories));
}
function convert(c) {
  const ctx=c.context('converter');
  c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'report document',
    visible_facts:['Report document editor visible'],unknowns:['Persistence remains unverified']},
    transitions:Object.entries(ctx.payload.evidence).map(([id,e])=>({evidence_id:id,
      before_frame_id:e.frame_ids[0],after_frame_id:e.frame_ids[1],operation:'Inspect report editor',
      observed_changes:[id==='E1'?'Report document editor Save menu available':id==='E2'?'Report document filename displayed':'Window visible'],
      unchanged:[],unknowns:[]})),segments:Object.keys(ctx.payload.evidence).map(id=>({summary:'Report document editor inspection',evidence_ids:[id]}))});
}
function review(ids,decision='recheck') {
  return {ids,decision,observed_result:'Report editor observed',applicability:'Historical conditions require checking',reason:'Check the original condition against the current report UI'};
}
function setup(mode=null,extra={}) {
  const c=new SUZController({...options,...extra,...(mode?{contextEvolution:config(mode)}:{})});
  c.observe({base64});plan(c);action(c);
  monitor(c,'uncertain',[1,2,3].map(n=>({kind:'finding',conclusion:`Save report document editor finding ${n}`,
    condition:`Only when report editor condition ${n} holds`,operation:'Save report document editor',next_step:'Inspect report control',evidence_ids:['E1']})));
  const ids=c.memory.state.items.map(m=>m.id),target=ids.at(-1);
  plan(c,[review([target],'apply'),review(ids.filter(id=>id!==target))]);
  return {c,ids,target};
}
function train(mode=null,extra={}) {
  const f=setup(mode,extra);
  for(let i=0;i<2;i++){action(f.c);monitor(f.c);}
  return f;
}
function learner(c) {return structuredClone(c.snapshot().contextEvolution);}
function preserved(c) {
  const s=c.snapshot();
  return structuredClone({memory:s.memory,evidence:s.evidence,transitions:s.transitions,frames:s.frames,
    verification:s.verification,planner:s.planner,obligations:s.obligations,recoveryItems:s.recoveryItems,
    guiContext:s.guiContext,goalIssues:s.goalIssues});
}

test('accepted production feedback evolves presentation; shadow/off requests, native schedule and images stay identical',()=>{
  const variants=[null,'shadow','enforce'].map(mode=>train(mode));
  for(const {c,ids} of variants)plan(c,[review(ids)]); // Unpin without changing the learned feedback.
  const before=variants.map(({c})=>preserved(c));
  const contexts=variants.map(({c})=>c.context('solver'));
  assert.deepEqual(contexts[1],contexts[0]);
  assert.notDeepEqual(contexts[2].payload.memory.map(m=>m.id),contexts[0].payload.memory.map(m=>m.id));
  assert.deepEqual(contexts[2].images,contexts[0].images);
  assert.deepEqual(contexts[2].payload.memory.map(m=>m.id).sort(),contexts[0].payload.memory.map(m=>m.id).sort());
  for(const m of contexts[2].payload.memory)assert.deepEqual(m,contexts[0].payload.memory.find(b=>b.id===m.id));
  for(const key of ['original_task','obligations','recovery_items','verification','evidence','hld_controls','route_execution'])
    assert.deepEqual(contexts[2].payload[key],contexts[0].payload[key],key);
  for(const [i,{c}] of variants.entries()) {
    assert.deepEqual(preserved(c),before[i]);
    assert.deepEqual(c.state.supplied.solver.memory_ids,contexts[i].payload.memory.map(m=>m.id));
    assert.deepEqual(c.state.supplied.solver.evidence_ids,Object.keys(contexts[i].payload.evidence));
    assert.deepEqual(c.schedule(),variants[0].c.schedule());
  }
  assert.ok(learner(variants[2].c).revision>0);
  assert.equal(variants[2].c.state.memoryOutcomes.every(x=>x.causal_benefit_proven===false),true);
  const learned=learner(variants[2].c);
  assert.deepEqual(variants[2].c.context('solver'),contexts[2]);
  assert.deepEqual(learner(variants[2].c),learned,'request presentation cannot reinforce itself');
});

test('low-ranked memory remains pinned by the active route with the complete condition and raw screenshots',()=>{
  const native=train(),candidate=train('enforce');
  const a=native.c.context('solver'),b=candidate.c.context('solver');
  assert.equal(b.payload.memory[0].id,candidate.target);
  assert.deepEqual(b.payload.memory[0],a.payload.memory[0]);
  assert.deepEqual(b.images,a.images);
  assert.equal(candidate.c.planner.active().memory_use[0].id,candidate.target);
});

test('malformed and uncertain Monitor returns cannot train; repeated accepted evidence is counted once',()=>{
  const {c}=setup('enforce');action(c);c.context('monitor');
  const before=learner(c),bad=answer(c);bad.latest_action.evidence_id='E999';
  assert.throws(()=>c.apply('monitor',bad),/latest-action/);
  assert.deepEqual(learner(c),before);
  c.apply('monitor',answer(c,'uncertain'));
  assert.deepEqual(learner(c),before);
  action(c);monitor(c);
  const once=learner(c);monitor(c);
  assert.deepEqual(learner(c),once);
});

test('task-bound learned state survives checkpoint restore and opt-out restores baseline requests',()=>{
  const {c,ids}=train('enforce');plan(c,[review(ids)]);
  const state=c.snapshot(),restored=new SUZController({...options,contextEvolution:config('enforce'),state:structuredClone(state)});
  restored.restoreFrames(state.frames.map(f=>({...f,base64})));
  assert.deepEqual(restored.context('solver'),c.context('solver'));
  assert.deepEqual(learner(restored),learner(c));
  assert.throws(()=>new SUZController({...options,taskId:'another-task',contextEvolution:config('enforce'),state:structuredClone(state)}),/cross-task|incompatible/);
  const off=new SUZController({...options,state:structuredClone(state)}),plain=structuredClone(state);
  delete plain.contextEvolution;
  const baseline=new SUZController({...options,state:plain});
  for(const x of [off,baseline])x.restoreFrames(state.frames.map(f=>({...f,base64})));
  assert.deepEqual(off.context('solver'),baseline.context('solver'));
});

test('trained memory preferences never enter Critic or Planner contract requests',()=>{
  const flags={activeVerification:true,hldCritic:true,reliableEvidence:true};
  const a=train(null,flags),b=train('enforce',flags);
  for(const stage of ['verify','verdict','audit'])assert.deepEqual(b.c.context('critic',stage),a.c.context('critic',stage));
  a.c.plannerContract=true;b.c.plannerContract=true;
  assert.deepEqual(b.c.context('planner','contract'),a.c.context('planner','contract'));
});

test('learned evidence priority changes historical information order without rewriting its content or freshness',()=>{
  const variants=[setup(),setup('enforce')];
  for(const {c,ids} of variants) {
    convert(c);
    for(let i=0;i<2;i++){action(c);convert(c);monitor(c,'effective');}
    action(c);convert(c);monitor(c,'uncertain');
    plan(c,[review(ids)]);
  }
  const original=variants.map(({c})=>structuredClone(c.guiContext.snapshot()));
  const [a,b]=variants.map(({c})=>c.context('solver'));
  assert.notDeepEqual(b.payload.structured_context.facts,a.payload.structured_context.facts);
  assert.deepEqual(b.payload.structured_context.facts.map(JSON.stringify).sort(),a.payload.structured_context.facts.map(JSON.stringify).sort());
  assert.equal(b.payload.structured_context.facts.at(-1).frame_id,'F4');
  assert.equal(b.payload.structured_context.facts.find(x=>x.frame_id==='F1').current_frame_match,false);
  assert.deepEqual(b.images,a.images);
  variants.forEach(({c},i)=>assert.deepEqual(c.guiContext.snapshot(),original[i]));
});
