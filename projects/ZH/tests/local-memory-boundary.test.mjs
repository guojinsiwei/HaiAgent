import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../yz_source/src/controller.mjs';
import {configId, experienceId} from '../yz_source/src/collaboration-experience.mjs';

process.env.HLD_PLANNER_PROTOCOL = '2';
const base64 = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const instruction = 'Save the report document and inspect its visible filename';
const archiveMarkers = ['OLD_ROUTE_ALTERNATIVE', 'OLD_ROUTE_EVALUATION',
  'OLD_SEGMENT_LESSON', 'OLD_TRANSITION_INTERPRETATION', 'OLD_STRUCTURED_LESSON',
  'OLD_DIAGNOSIS_LESSON'];

function seed(enabled, structuredContext = true, extra = {}) {
  const c = new SUZController({taskId:'boundary-test', instruction,
    taskMemoryEnabled:enabled, structuredContext, ...extra});
  c.observe({base64});
  const planningContext = c.context('planner');
  c.apply('planner', {
    task_model:{problem:instruction,environment:'editor',unknowns:[]},
    new_routes:[
      {id:'N1',hypothesis:'CURRENT_PLAN: use the Save menu',mechanism:'Open Save As',target:'report',
        steps:['Open the current Save menu','Inspect the filename'],progress_signal:'filename visible',
        abandon_when:'dialog blocked',evidence_ids:[]},
      {id:'N2',hypothesis:'OLD_ROUTE_ALTERNATIVE',mechanism:'Use a previous alternate workflow',target:'report',
        steps:['Open alternate menu','Inspect output'],progress_signal:'filename visible',
        abandon_when:'dialog blocked',evidence_ids:[]}
    ],
    evaluations:[
      {route_id:'N1',suitability:.9,disposition:'retain',reason:'current screen',evidence_ids:[]},
      {route_id:'N2',suitability:.5,disposition:'retain',reason:'old alternate',evidence_ids:[]}
    ],reason:'visible editor',evidence_ids:[],
    ...(planningContext.payload.collaboration ? {collaboration_review:
      planningContext.payload.collaboration.experiences.map(row => ({experience_id:row.id,
        decision:'recheck',reason:'Inspect current filename',handoff:'Await a current screenshot check',evidence_ids:[]}))} : {})
  });
  c.planner.active().evaluation.reason = 'OLD_ROUTE_EVALUATION';
  for(let i = 1; i <= 9; i++) {
    c.propose({actions:[`pyautogui.click(${i}, 20)`],description:`RAW_ACTION_${i}: inspect report`});
    c.observe({base64,receipt:{status:'success',publicMessage:`RAW_RECEIPT_${i}`}});
    const {payload} = c.context('converter');
    const ids = Object.keys(payload.evidence);
    c.apply('converter', {
      current_state:{frame_id:c.state.current,app:'Editor',surface:'Report save dialog',
        visible_facts:['CURRENT_SCREEN: filename is visible'],unknowns:['Persistence unverified']},
      transitions:ids.map(id => ({evidence_id:id,before_frame_id:payload.evidence[id].frame_ids[0],
        after_frame_id:payload.evidence[id].frame_ids[1],operation:id === 'E1' ? 'OLD_TRANSITION_INTERPRETATION' : 'Inspect the report',
        observed_changes:['Dialog visible'],unchanged:[],unknowns:['Persistence unverified']})),
      segments:ids.map(id => ({summary:'OLD_SEGMENT_LESSON: report save workaround',evidence_ids:[id]}))
    });
  }
  c.state.diagnosis = {frame_id:'F2',source_route:'D1',selected_route:'D1',
    alternatives:[{hypothesis:'OLD_DIAGNOSIS_LESSON',check:'retry old menu',difference:'old lesson',evidence_ids:['E1']}]};
  c.state.feedback.push({role:'monitor',step:c.state.step,verdict:'uncertain',
    reason:'LATEST_FEEDBACK: visible filename needs confirmation',evidence_ids:['E9']});
  if(c.guiContext)c.guiContext.context.update({analysis_and_conclusions:[{
    text:'OLD_STRUCTURED_LESSON: failed before, use the alternate route',evidence_ids:['E1'],
    frame_id:'F1',source:'monitor',temporal_scope:'historical',interpretation:true
  }]},c.state.evidence);
  return c;
}

for(const structured of [false,true]) {
  test(`disabled memory closes alternate semantic/context channels (structured=${structured})`, () => {
    const c = seed(false, structured);
    const archives = () => structuredClone({semantic:c.semantic.state,planner:c.planner.state,
      gui:c.guiContext?.snapshot(),diagnosis:c.state.diagnosis});
    const before = archives();
    for(const role of ['planner','solver','monitor','converter']) {
      const ctx = c.context(role),serialized = JSON.stringify(ctx.payload);
      for(const marker of archiveMarkers)assert.ok(!serialized.includes(marker), `${role} leaked ${marker}`);
      assert.equal(ctx.payload.original_task,instruction);
      assert.ok(ctx.images.some(f => f.id === 'F9'),`${role} lost current screenshot`);
      assert.ok(serialized.includes('CURRENT_SCREEN'),`${role} lost current observation`);
      if(role !== 'converter') {
        assert.ok(serialized.includes('CURRENT_PLAN'),`${role} lost current plan`);
        assert.ok(serialized.includes('LATEST_FEEDBACK'),`${role} lost immediate feedback`);
        assert.ok(ctx.payload.evidence.E9,`${role} lost latest executed transition`);
        assert.deepEqual(ctx.payload.memory ?? [],[]);
        assert.deepEqual(c.state.supplied[role].memory_ids,[]);
      }
      assert.ok(!ctx.system.includes('memories:[{kind:'),`${role} still asks for memory generation`);
    }
    assert.deepEqual(archives(),before,'context projection must not rewrite archival evidence');
  });
}

test('full arm retains its historical semantic and route context', () => {
  const c = seed(true);
  const planner = c.context('planner').payload;
  const serialized = JSON.stringify(planner);
  for(const marker of ['OLD_ROUTE_ALTERNATIVE','OLD_ROUTE_EVALUATION','OLD_SEGMENT_LESSON',
    'OLD_STRUCTURED_LESSON','OLD_DIAGNOSIS_LESSON'])assert.ok(serialized.includes(marker),`full arm unexpectedly lost ${marker}`);
  assert.ok(c.context('monitor').system.includes('memories:[{kind:'));
});

test('disabled memory bypasses archive retrieval rather than trimming its output later', () => {
  const c = seed(false);
  c.semantic.recall = () => {throw new Error('historical semantic retrieval called');};
  c.guiContext.recallTransitions = () => {throw new Error('historical transition retrieval called');};
  c.guiContext.view = () => {throw new Error('historical structured retrieval called');};
  for(const role of ['planner','solver','monitor','converter'])assert.doesNotThrow(() => c.context(role));
});

test('disabled planner can continue the active plan without evaluating hidden alternatives', () => {
  const c = seed(false);
  c.planner.queue('route_window');
  const ctx = c.context('planner');
  assert.deepEqual(ctx.payload.retained_routes.map(r => r.id),['D1']);
  assert.doesNotThrow(() => c.apply('planner', {
    new_routes:[],evaluations:[{route_id:'D1',suitability:.8,disposition:'retain',
      reason:'Current plan remains applicable to the current screenshot',evidence_ids:['E9']}],
    reason:'Continue current plan',evidence_ids:['E9']
  }));
  assert.equal(c.planner.state.active,'D1');
  assert.ok(!c.planner.state.routes.some(r => r.id === 'D2'));
});

test('stale Converter interpretations cannot masquerade as current context', () => {
  const c = seed(false);
  c.propose({actions:['pyautogui.click(10, 20)'],description:'Inspect a newer screen'});
  c.observe({base64,receipt:{status:'success',publicMessage:'New raw receipt'}});
  const ctx = c.context('solver');
  assert.ok(ctx.images.some(f => f.id === 'F10'));
  assert.ok(ctx.payload.evidence.E10);
  assert.equal(ctx.payload.semantic_trace.current,null);
  assert.ok(!JSON.stringify(ctx.payload.semantic_trace).includes('CURRENT_SCREEN'));
});

test('without-local keeps independently enabled cross-task experience', () => {
  const row = {kind:'task',condition:'Saving a report document from an editor',
    avoid_when:'The filename has already been verified',lesson:'CROSS_TASK_LESSON: verify the saved filename',
    roles:{planner:'Plan a filename inspection',solver:'Inspect the saved filename',monitor:'Check filename visibility'},
    signals:['report','save','filename']};
  const experience = {...row,id:experienceId(row)};
  const experiences = [experience];
  const evolution = {schema_version:1,mode:'enforce',version_id:configId(experiences),experiences};
  const c = seed(false,true,{collaborationEvolution:evolution,adaptiveRecovery:true});
  for(const role of ['planner','solver','monitor']) {
    const ctx = c.context(role);
    assert.equal(ctx.payload.collaboration.experiences[0].id,experience.id);
    assert.ok(JSON.stringify(ctx.payload).includes('CROSS_TASK_LESSON'));
    assert.deepEqual(ctx.payload.memory,[]);
  }
});
