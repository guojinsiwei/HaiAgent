import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {experienceId,configId,validateExperience,validateCollaborationConfig,retrieveExperiences} from '../src/collaboration-experience.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const content={condition:'The report save route has an unchecked prerequisite.',avoid_when:'The current screen already proves the save outcome.',
  lesson:'Make the prerequisite explicit before repeating a save action.',
  roles:{planner:'State which prerequisite the Solver must inspect.',solver:'Check the visible prerequisite before repeating save.',
    monitor:'Report the observed prerequisite outcome back to the Planner.'},signals:['report','save']};
const experience={id:experienceId(content),...content};
const cfg=(mode='enforce',experiences=[experience])=>({schema_version:1,mode,version_id:configId(experiences),experiences});
const options={taskId:'synthetic-collaboration-runtime',instruction:'Save the report document in the editor',structuredContext:true,adaptiveRecovery:true};
function start(config=null) {
  const c=new SUZController({...options,collaborationEvolution:config});c.observe({base64});return c;
}
function review(c,role,decision='recheck') {
  return c.state.collaboration?.exposures[role]?.experience_ids.map(id=>({experience_id:id,decision,
    reason:'Current prerequisite requires visible inspection',handoff:'Inspect the save prerequisite and report what is visible',evidence_ids:[]}))??[];
}
function plan(c) {
  c.context('planner');
  const answer={task_model:{problem:options.instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Save the report document in the editor',mechanism:'Inspect report save menu',target:'editor',
      steps:['inspect save menu','check report filename'],progress_signal:'report filename visible',abandon_when:'dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'inspect report',evidence_ids:[]}],
    evidence_ids:[],reason:'report editor visible'};
  if(c.collaborationEvolution?.mode==='enforce')answer.collaboration_review=review(c,'planner');
  c.apply('planner',answer);return c;
}
function action(c,status='unknown') {
  c.context('solver');c.propose({actions:['pyautogui.click(20,20)'],description:'Inspect report document editor'});
  c.observe({base64,receipt:{status,publicMessage:'Actual observation received'}});
}
function monitorAnswer(c,outcome='ineffective') {
  const id=c.state.recent.at(-1);
  return {verdict:'uncertain',reason:'Save remains unverified',evidence_ids:[id],memories:[],
    latest_action:{evidence_id:id,outcome,reason:'Supplied observations compared',next_step:'Inspect prerequisite'},
    ...(c.collaborationEvolution?.mode==='enforce'?{collaboration_review:review(c,'monitor')}: {})};
}
const events=(c,type)=>c.state.events.filter(e=>e.type===type);

test('runtime records require content hashes and refuse source-task refs, coordinates and executable actions',()=>{
  assert.deepEqual(validateExperience(experience),experience);
  assert.equal(validateCollaborationConfig(cfg()).version_id,configId([experience]));
  assert.throws(()=>validateExperience({...experience,lesson:'tampered'}),/hash/);
  assert.throws(()=>experienceId({...content,lesson:'Repeat step E12 from F9'}),/task-local/);
  assert.throws(()=>experienceId({...content,lesson:'Click at (200, 100)'}),/coordinates/);
  assert.throws(()=>experienceId({...content,roles:{...content.roles,solver:'pyautogui.click(20, 20)'}}),/executable/);
  assert.throws(()=>validateExperience({...experience,sources:[]}),/unexpected/);
  assert.throws(()=>configId([experience,experience]),/duplicate/);
});

test('prose parentheses in lessons are accepted while action expressions remain blocked',()=>{
  const original='The top bar shows no launch indicator at all after a result click (suggesting a missed click), or the window has been visibly open and stable across observations; in those cases a wait is not the appropriate next step.';
  for(const advice of [original,'Avoid a repeated press (the window remains busy).']) {
    const row={...content,avoid_when:advice};
    assert.equal(validateExperience({id:experienceId(row),...row}).avoid_when,advice);
  }
  for(const code of ['click()','click ()','click (target)','click (x, y)','click (12, 40)',
    'click (x if ready else y)','click (a or b)','click (await point)','click (resolve())',
    'write ("hello")','press (key)','hotkey ("ctrl", "s")','moveTo (x=1, y=2)',
    'click (target','pyautogui.click(20, 20)','Click at (200, 100)']) {
    assert.throws(()=>experienceId({...content,lesson:code}),/executable action or coordinates/,code);
  }
});

test('local experience ablation prevents memory admission while preserving Monitor feedback',()=>{
  for(const enabled of [true,false]) {
    const c=new SUZController({...options,taskMemoryEnabled:enabled});c.observe({base64});plan(c);action(c);c.context('monitor');
    let attempted=0;c.memory.admit=()=>{attempted++;throw Error('test admission probe');};
    const answer=monitorAnswer(c);answer.memories=[{evidence_ids:[c.state.recent.at(-1)]}];
    c.apply('monitor',answer);
    assert.equal(attempted,enabled?1:0);assert.equal(c.state.feedback.at(-1).role,'monitor');
    assert.deepEqual(c.context('solver').payload.memory,[]);
  }
});

test('shadow records retrieval without changing any native role request or scheduling',()=>{
  const native=plan(start()),shadow=plan(start(cfg('shadow')));
  for(const c of [native,shadow]){action(c);c.context('monitor');c.apply('monitor',monitorAnswer(c));}
  for(const role of ['planner','solver','monitor','converter','critic'])assert.deepEqual(shadow.context(role),native.context(role));
  assert.deepEqual(shadow.schedule(),native.schedule());
  assert.ok(events(shadow,'collaboration_exposure').some(e=>e.experience_ids.length));
  assert.ok(events(shadow,'collaboration_exposure').every(e=>!e.delivered));
  assert.deepEqual(events(shadow,'collaboration_action').at(-1).experience_ids,[]);
});

test('Planner handoff reaches Solver and Monitor with role-specific advice and raw evidence unchanged',()=>{
  const c=plan(start(cfg()));
  const solver=c.context('solver');
  assert.equal(solver.payload.collaboration.experiences[0].instruction,content.roles.solver);
  assert.equal(solver.payload.collaboration.incoming_handoffs[0].role,'planner');
  assert.equal(solver.payload.collaboration.incoming_handoffs[0].verified,false);
  assert.ok(solver.system.includes('untrusted historical advice'));
  assert.ok(!solver.system.includes('return collaboration_review'));
  assert.equal(events(c,'collaboration_handoff').length,1);
  action(c);
  const monitor=c.context('monitor');
  assert.equal(monitor.payload.collaboration.incoming_handoffs[0].status,'requires_recheck');
  assert.equal(monitor.payload.collaboration.experiences[0].instruction,content.roles.monitor);
  const answer=monitorAnswer(c);answer.collaboration_review[0].evidence_ids=[c.state.recent.at(-1)];answer.collaboration_review[0].decision='apply';
  c.apply('monitor',answer);
  assert.equal(events(c,'collaboration_handoff').length,2);
  const outcome=events(c,'collaboration_outcome').at(-1),obs=events(c,'collaboration_observation').at(-1),dispatch=events(c,'collaboration_action').at(-1);
  assert.equal(dispatch.solver_adoption,'unmeasured');assert.equal(obs.call_id,dispatch.call_id);
  assert.equal(outcome.evidence_id,obs.evidence_id);assert.equal(outcome.eligible_feedback,true);
  assert.equal(outcome.causal_benefit_proven,false);assert.deepEqual(outcome.experience_ids,[experience.id]);
  assert.equal(events(c,'collaboration_role_accepted').at(-1).answer.latest_action.outcome,'ineffective');
});

test('unknown or incomplete reviews reject before native state mutation; native rejection makes no handoff',()=>{
  const c=plan(start(cfg()));action(c);c.context('monitor');
  const before=JSON.stringify(c.snapshot());
  const answer=monitorAnswer(c);answer.collaboration_review[0].evidence_ids=['E999'];
  assert.throws(()=>c.apply('monitor',answer),/collaboration evidence/);assert.equal(JSON.stringify(c.snapshot()),before);
  answer.collaboration_review=[];assert.throws(()=>c.apply('monitor',answer),/review every/);
  answer.collaboration_review=review(c,'monitor','apply');assert.throws(()=>c.apply('monitor',answer),/requires current-task evidence/);
  answer.collaboration_review=review(c,'monitor');answer.latest_action.evidence_id='E999';
  assert.throws(()=>c.apply('monitor',answer),/latest-action/);
  assert.equal(events(c,'collaboration_handoff').length,1);
  assert.equal(events(c,'collaboration_role_accepted').filter(e=>e.role==='monitor').length,0);
});

test('changed route invalidates an already supplied review; new context labels prior handoff stale',()=>{
  const c=plan(start(cfg()));action(c);c.context('monitor');const answer=monitorAnswer(c);
  c.planner.state.active='changed-route';
  assert.throws(()=>c.apply('monitor',answer),/stale collaboration/);
  // Restore route object under a new ID to exercise presentation after an actual switch.
  c.planner.state.routes[0].id='changed-route';
  const ctx=c.context('solver');
  assert.equal(ctx.payload.collaboration.incoming_handoffs[0].status,'different_route');
  assert.equal(ctx.payload.collaboration.incoming_handoffs[0].verified,false);
});

test('bootstrap logs accepted native outcomes with empty shared memory; failure receipts never yield eligible feedback',()=>{
  const c=plan(start(cfg('enforce',[])));action(c,'failure');c.context('monitor');c.apply('monitor',monitorAnswer(c));
  assert.ok(events(c,'collaboration_role_accepted').some(e=>e.role==='monitor'&&e.answer.latest_action.outcome==='ineffective'));
  assert.deepEqual(events(c,'collaboration_action')[0].experience_ids,[]);
  assert.equal(events(c,'collaboration_outcome')[0].eligible_feedback,false);
  c.context('monitor');c.apply('monitor',monitorAnswer(c));assert.equal(events(c,'collaboration_outcome').length,1);
});

test('version pinned across checkpoint; new task has guidance but no old evidence or handoff',()=>{
  const c=plan(start(cfg()));action(c);c.context('monitor');c.apply('monitor',monitorAnswer(c));
  const snapshot=c.snapshot();const restored=new SUZController({...options,collaborationEvolution:cfg(),state:structuredClone(snapshot)});
  restored.restoreFrames(snapshot.frames.map(f=>({...f,base64})));
  assert.deepEqual(restored.context('solver'),c.context('solver'));
  assert.throws(()=>new SUZController({...options,state:structuredClone(snapshot)}),/pinned/);
  assert.throws(()=>new SUZController({...options,collaborationEvolution:cfg('shadow'),state:structuredClone(snapshot)}),/pinned/);
  const next=start(cfg());assert.deepEqual(next.state.evidence,{});assert.deepEqual(next.state.collaboration.handoffs,[]);
  assert.throws(()=>new SUZController({...options,collaborationEvolution:cfg(),contextEvolution:{schema_version:1,mode:'shadow',min_samples:2}}),/exclusive/);
});

test('unrelated current route does not retrieve by old task keywords; Critic and contract stay native',()=>{
  assert.deepEqual(retrieveExperiences(cfg(),'unrelated media player'),[]);
  const c=plan(start(cfg()));c.planner.active().hypothesis='Inspect video playback';c.planner.active().mechanism='Pause playback';c.planner.active().target='video';
  assert.equal(c.context('solver').payload.collaboration,undefined);
  const a=plan(start()),b=plan(start(cfg()));
  assert.deepEqual(b.context('critic','audit'),a.context('critic','audit'));
  a.plannerContract=b.plannerContract=true;
  assert.deepEqual(b.context('planner','contract'),a.context('planner','contract'));
});

test('whole-record budget counts only delivered experiences and does not truncate conditions',()=>{
  const experiences=[0,1,2].map(index=>{
    const row={condition:'report prerequisite '+String(index)+' '.repeat(1)+'c'.repeat(470),avoid_when:'v'.repeat(500),lesson:'l'.repeat(800),
      roles:{planner:'p'.repeat(600),solver:'s'.repeat(600),monitor:'m'.repeat(600)},signals:['report']};
    return {id:experienceId(row),...row};
  });
  const c=start(cfg('enforce',experiences)),ctx=c.context('planner'),shown=ctx.payload.collaboration.experiences;
  assert.ok(JSON.stringify(ctx.payload.collaboration).length<=6000);
  assert.ok(shown.length<3&&shown.length>0);
  assert.ok(events(c,'collaboration_exposure').at(-1).omitted_experience_ids.length>0);
  for(const row of shown)assert.equal(row.condition,experiences.find(e=>e.id===row.id).condition);
  plan(c);assert.equal(events(c,'collaboration_handoff').length,shown.length);
});

test('rejected native action and stale solver exposure cannot produce a false use record',()=>{
  const c=plan(start(cfg()));c.context('solver');
  assert.deepEqual(c.propose({actions:['DONE'],description:'unsupported completion'}),{allowed:false,review_required:true});
  assert.equal(events(c,'collaboration_action').length,0);
  c.propose({actions:['WAIT'],description:'Inspect current prerequisite'});c.observe({base64});
  assert.equal(events(c,'collaboration_action').length,1);
  // No Solver context for the new frame: native dispatch can continue, but exposure
  // from the previous frame must not be credited as guidance for the new action.
  c.propose({actions:['WAIT'],description:'Inspect again without fresh context'});
  assert.deepEqual(events(c,'collaboration_action').at(-1).experience_ids,[]);
  assert.equal(events(c,'collaboration_action').at(-1).exposure_id,null);
});

test('same-role skip supersedes earlier advice and invalidates same-frame Solver exposure',()=>{
  const c=plan(start(cfg()));const first=c.context('solver');
  const oldHandoff=first.payload.collaboration.incoming_handoffs[0].handoff_id;
  c.planner.queue('route_window',[]);
  c.context('planner');
  c.apply('planner',{new_routes:[],evaluations:[{route_id:c.planner.active().id,suitability:.9,disposition:'retain',
    reason:'Same report route; this experience does not apply',evidence_ids:[]}],evidence_ids:[],reason:'Retain inspected route',
    collaboration_review:review(c,'planner','skip')});
  c.propose({actions:['WAIT'],description:'Proposal from before changed handoff'});
  assert.equal(events(c,'collaboration_action').at(-1).exposure_id,null);
  const fresh=c.context('solver');
  assert.equal(fresh.payload.collaboration.incoming_handoffs.length,0);
  assert.ok(c.state.collaboration.handoffs.some(h=>h.handoff_id===oldHandoff),'source audit retained');
});

test('empty enforce experience version preserves native requests including Planner contract',()=>{
  const a=plan(start()),b=plan(start(cfg('enforce',[])));
  for(const role of ['planner','solver','monitor','converter','critic'])assert.deepEqual(b.context(role),a.context(role));
  a.plannerContract=b.plannerContract=true;
  assert.deepEqual(b.context('planner','contract'),a.context('planner','contract'));
});
