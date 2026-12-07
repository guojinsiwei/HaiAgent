import {test} from 'node:test';
import assert from 'node:assert/strict';
import {SUZController} from '../src/controller.mjs';
import {experienceId,configId,retrieveExperiences,COLLABORATION_RULES,COLLABORATION_REVIEW_RULES} from '../src/collaboration-experience.mjs';

// Synthetic runtime scenarios only: these do not establish real-task benefit.
process.env.HLD_PLANNER_PROTOCOL='2';
const image='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
function experience(signals,lesson='Check the stated prerequisite against current observations.') {
  const value={condition:'A relevant prerequisite remains unresolved.',avoid_when:'Current observations already resolve the prerequisite.',lesson,
    roles:{planner:'Identify what remains uncertain.',solver:'Inspect the prerequisite.',monitor:'Report the observed result.'},signals};
  return {id:experienceId(value),...value};
}
const cfg=experiences=>({schema_version:1,mode:'enforce',version_id:configId(experiences),experiences});
function start(experiences=[]) {
  const c=new SUZController({taskId:'synthetic-retrieval',instruction:'Inspect the editor layout',structuredContext:true,
    adaptiveRecovery:true,collaborationEvolution:cfg(experiences)});
  c.observe({base64:image});c.context('planner');
  c.apply('planner',{task_model:{problem:'Inspect the editor layout',environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Inspect editor layout',mechanism:'Read toolbar labels',target:'editor',
      steps:['Read toolbar labels','Compare visible layout'],progress_signal:'Toolbar understood',abandon_when:'Application unavailable',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'Inspect toolbar',evidence_ids:[]}],evidence_ids:[],reason:'Editor visible',
    collaboration_review:[]});return c;
}
function action(c) {c.context('solver');c.propose({actions:['WAIT'],description:'Observe toolbar layout'});c.observe({base64:image});}
function reviews(c,role) {return c.state.collaboration.exposures[role].experience_ids.map(experience_id=>({experience_id,decision:'recheck',
  reason:'Check against the current observation',handoff:'Inspect the stated prerequisite',evidence_ids:[]}));}

test('long retrieval phrases tolerate word order, inflection and bounded synonyms',()=>{
  const row=experience(['planner rejection unknown evidence references']);
  assert.deepEqual(retrieveExperiences(cfg([row]),'Unknown evidence citations were rejected by the planner'),[row]);
  const repeat=experience(['repeated role rejection anomaly signal']);
  assert.deepEqual(retrieveExperiences(cfg([repeat]),'Anomaly: recurring refusal'),[repeat]);
});
test('long signals need multiple informative matching terms, never generic context or one overlap',()=>{
  const row=experience(['planner rejection unknown evidence references']);
  for(const query of ['current planner task state action','evidence','unknown','planner rejection'])
    assert.deepEqual(retrieveExperiences(cfg([row]),query),[]);
  const generic=experience(['task','current','state','current task state']);
  assert.deepEqual(retrieveExperiences(cfg([generic]),'current task state'),[]);
});
test('short informative English and Chinese signals retain exact and normalized matches without substrings',()=>{
  for(const [signal,query] of [['save','The dialog can save this document'],['login','Sign-in form'],['保存','请检查保存结果']]) {
    const row=experience([signal]);assert.deepEqual(retrieveExperiences(cfg([row]),query),[row]);
  }
  assert.deepEqual(retrieveExperiences(cfg([experience(['save'])]),'screensaver'),[]);
});
test('retrieval cap is three even if a caller requests a larger limit and rank ties are deterministic',()=>{
  const rows=Array.from({length:5},(_,i)=>experience(['toolbar'],`Inspect prerequisite variant ${i}.`));
  assert.deepEqual(retrieveExperiences(cfg(rows),'toolbar',20),[...rows].sort((a,b)=>a.id.localeCompare(b.id)).slice(0,3));
  assert.deepEqual(retrieveExperiences(cfg(rows),'toolbar',0),[]);
});
test('currently unresolved role errors enrich retrieval, successful native recovery removes them',()=>{
  const row=experience(['monitor rejection missing evidence references']),c=start([row]);action(c);
  c.roleError('monitor','Missing evidence references: rejection while interpreting citations');
  assert.deepEqual(retrieveExperiences(cfg([row]),c.collaborationQuery()),[row]);
  c.context('monitor');const id=c.state.recent.at(-1);
  c.apply('monitor',{verdict:'uncertain',reason:'Toolbar inspected',evidence_ids:[id],memories:[],
    latest_action:{evidence_id:id,outcome:'effective',reason:'Toolbar observation received'},collaboration_review:reviews(c,'monitor')});
  assert.equal(c.state.activeRoleErrors.monitor,undefined);assert.ok(c.state.roleErrors.length>0);
  assert.ok(!c.collaborationQuery().includes('Missing evidence references'));
  assert.deepEqual(retrieveExperiences(cfg([row]),c.collaborationQuery()),[]);
});
test('route switch and switch-away-then-back exclude unresolved residue from the prior route',()=>{
  const c=start();c.roleError('monitor','Historical missing evidence references');
  const original=c.planner.state.active;
  c.event('semantic_route_selected',{from:original,to:'other-route'});c.planner.state.active='other-route';
  assert.ok(!c.collaborationQuery().includes('Historical missing'));
  c.event('semantic_route_selected',{from:'other-route',to:original});c.planner.state.active=original;
  assert.ok(!c.collaborationQuery().includes('Historical missing'));
  c.roleError('monitor','Fresh missing evidence references');assert.ok(c.collaborationQuery().includes('Fresh missing'));
});
test('same-route selection does not erase a current failure; later accepted role event does',()=>{
  const c=start();c.roleError('monitor','Current protocol rejection');
  c.event('semantic_route_selected',{from:c.planner.state.active,to:c.planner.state.active});
  assert.ok(c.collaborationQuery().includes('Current protocol rejection'));
  c.event('role_applied',{role:'monitor'});
  assert.ok(!c.collaborationQuery().includes('Current protocol rejection'));
});
test('a new observation excludes an older error even before that role runs again',()=>{
  const c=start();c.roleError('monitor','Old protocol rejection');
  assert.ok(c.collaborationQuery().includes('Old protocol rejection'));action(c);
  assert.ok(c.state.activeRoleErrors.monitor,'native unresolved error audit is preserved');
  assert.ok(!c.collaborationQuery().includes('Old protocol rejection'));
});
test('ordinary pending conversion supplies action semantics and cannot fabricate partition rejection keywords',()=>{
  const row=experience(['semantic trace segment partition batch','converter partition rejection chronological order','trace pending coverage not ready']);
  const c=start([row]);action(c);const query=c.collaborationQuery();
  assert.ok(query.includes('Observe toolbar layout'));assert.ok(!query.includes('partition'));
  assert.deepEqual(retrieveExperiences(cfg([row]),query),[]);
  c.roleError('converter','Trace segment partition rejected: chronological order is invalid');
  assert.deepEqual(retrieveExperiences(cfg([row]),c.collaborationQuery()),[row]);
});
test('only pending recovery tied to this route contributes; superseded and old route rows do not',()=>{
  const c=start();action(c);const id=c.state.recent.at(-1),active=c.planner.state.active;
  c.state.recoveryItems=[{status:'pending',step:c.state.step,evidence_id:id,reason:'Inspect unresolved dialog',next_step:'Check permission'},
    {status:'superseded_by_effective_action',step:c.state.step,evidence_id:id,reason:'Obsolete recovery marker'}];
  assert.ok(c.collaborationQuery().includes('Inspect unresolved dialog'));
  assert.ok(!c.collaborationQuery().includes('Obsolete recovery marker'));
  c.state.evidence[id].semanticRoute='another-route';
  assert.ok(!c.collaborationQuery().includes('Inspect unresolved dialog'));
  c.state.evidence[id].semanticRoute=active;
  c.event('semantic_route_selected',{from:active,to:'another-route'});
  assert.ok(!c.collaborationQuery().includes('Inspect unresolved dialog'));
});
test('native pending feedback must describe the current observation; historical and effective feedback excluded',()=>{
  const c=start();action(c);const id=c.state.recent.at(-1);
  const row={role:'monitor',step:c.state.step,reason:'Pending decisive inspection',latest_action:{evidence_id:id,outcome:'pending',reason:'Prerequisite unknown',next_step:'Inspect identity'}};
  c.state.feedback.push(row);assert.ok(c.collaborationQuery().includes('Pending decisive inspection'));
  row.step--;assert.ok(!c.collaborationQuery().includes('Pending decisive inspection'));
  row.step++;row.latest_action.outcome='effective';assert.ok(!c.collaborationQuery().includes('Pending decisive inspection'));
});
test('collaboration-generated handoffs cannot retrieve their own otherwise unrelated experience',()=>{
  const row=experience(['save']),c=start([row]);
  c.state.collaboration.handoffs.push({experience_id:row.id,role:'planner',decision:'recheck',route_id:c.planner.state.active,
    frame_id:c.state.current,reason:'Please save',handoff:'Please save'});
  assert.deepEqual(retrieveExperiences(cfg([row]),c.collaborationQuery()),[]);
});
test('only currently pending verification text contributes, completed and switched checks excluded',()=>{
  const c=start();c.verification.state={phase:'verifying',step:c.state.step+1,frame:c.state.current,
    checks:[{status:'pending',instruction:'Inspect final identity',expected:'Concrete identity readable',evidence_ids:[]}]};
  // Use a current genuine phase boundary after the route-selection event.
  c.state.step++;assert.ok(c.collaborationQuery().includes('Inspect final identity'));
  c.verification.state.checks[0].status='observed';assert.ok(!c.collaborationQuery().includes('Inspect final identity'));
  c.verification.state.checks[0].status='pending';c.verification.state.phase='verified';assert.ok(!c.collaborationQuery().includes('Inspect final identity'));
  c.verification.state.phase='verifying';c.event('semantic_route_selected',{from:c.planner.state.active,to:'other-route'});
  assert.ok(!c.collaborationQuery().includes('Inspect final identity'));
});
test('retrieval enrichment changes only collaboration fields and the exact collaboration rule suffix',()=>{
  const row=experience(['monitor rejection missing evidence references']),a=start(),b=start([row]);
  for(const c of [a,b]){action(c);c.roleError('monitor','Missing evidence references: rejection while interpreting citations');}
  for(const role of ['planner','solver','monitor']) {
    const native=a.context(role),enriched=b.context(role);assert.ok(enriched.payload.collaboration);
    delete enriched.payload.collaboration;
    const suffix='\n'+COLLABORATION_RULES+(['planner','monitor'].includes(role)?'\n'+COLLABORATION_REVIEW_RULES:'');
    assert.ok(enriched.system.endsWith(suffix));enriched.system=enriched.system.slice(0,-suffix.length);
    assert.deepEqual(enriched,native);
  }
});
