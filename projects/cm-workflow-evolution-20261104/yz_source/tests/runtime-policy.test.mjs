import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {SUZController} from '../src/controller.mjs';
import {validateRuntimePolicy,applyRuntimePolicy,runtimePolicyContext} from '../src/runtime-policy.mjs';
import {configId,validateCollaborationConfig,experienceId} from '../src/collaboration-experience.mjs';
import {reserveMemories,solverContext} from '../src/gui-context.mjs';

process.env.HLD_PLANNER_PROTOCOL='2';
const base64='iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII=';
const atom=(field,op,value)=>({field,op,value});
const rule=(target,select,effect,when={all:[]},id='conditional-priority')=>({id,target,when,select,effect});
const policy=(...rules)=>({schema_version:1,rules});
const program=policy(rule('memory',atom('record.text','contains','save prerequisite'),{priority:8}));
const cfg=(execution_policy=program,mode='enforce',experiences=[])=>({schema_version:1,mode,
  version_id:configId(experiences,execution_policy),experiences,...(execution_policy?{execution_policy}:{})});
const options={taskId:'synthetic-executable-policy',instruction:'Save the report document in the editor',structuredContext:true,adaptiveRecovery:true};
function start(config=null) {
  const c=new SUZController({...options,collaborationEvolution:config});c.observe({base64});c.context('planner');
  c.apply('planner',{task_model:{problem:options.instruction,environment:'editor',unknowns:[]},
    new_routes:[{id:'N1',hypothesis:'Save the report document in the editor',mechanism:'Inspect report save menu',target:'editor',
      steps:['inspect save menu','check filename'],progress_signal:'report filename visible',abandon_when:'dialog blocked',evidence_ids:[]}],
    evaluations:[{route_id:'N1',suitability:.9,disposition:'retain',reason:'inspect report',evidence_ids:[]}],
    evidence_ids:[],reason:'report editor visible',...(config?.mode==='enforce'?{collaboration_review:
      c.state.collaboration.exposures.planner.experience_ids.map(id=>({experience_id:id,decision:'recheck',reason:'Inspect prerequisite',handoff:'Check missing prerequisite',evidence_ids:[]}))}: {})});
  return c;
}
function action(c){c.propose({actions:['WAIT'],description:'Inspect report editor'});c.observe({base64});}
function populate(c) {
  for(let n=1;n<=3;n++) {
    action(c);const id=c.state.recent.at(-1);c.context('monitor');
    c.apply('monitor',{verdict:'uncertain',reason:'Report remains unverified',evidence_ids:[id],
      latest_action:{evidence_id:id,outcome:'uncertain',reason:'Need visible check',next_step:'Inspect editor'},
      memories:[{kind:'finding',conclusion:'Save report editor '+n,condition:n===1?'save prerequisite visible':'Only settings visible',
        operation:'Inspect',next_step:'Inspect',evidence_ids:[id]}],
      ...(c.collaborationEvolution?.mode==='enforce'?{collaboration_review:[]}: {})});
  }
  return c;
}

test('data-only program validates bounded conditions, typed operands and effects; old hashes stay exact',()=>{
  assert.deepEqual(validateRuntimePolicy(program),program);
  assert.equal(configId([]),createHash('sha256').update('[]').digest('hex'));
  assert.notEqual(configId([],program),configId([]));
  assert.deepEqual(validateCollaborationConfig(cfg()).execution_policy,program);
  assert.throws(()=>validateRuntimePolicy(policy(rule('memory',{all:[]},{omit:true}))),/stale handoffs/);
  assert.throws(()=>validateRuntimePolicy(policy(rule('memory',{all:[]},{priority:11}))),/priority/);
  assert.throws(()=>validateRuntimePolicy(policy(rule('information',atom('record.no_such_field','eq',true),{priority:1}))),/unknown predicate/);
  assert.throws(()=>validateRuntimePolicy(policy(rule('memory',atom('record.same_frame','eq','true'),{priority:1}))),/type mismatch/);
  assert.throws(()=>validateRuntimePolicy(policy({...program.rules[0],effect:{code:'process.exit()'}})),/invalid effect/);
  assert.throws(()=>validateRuntimePolicy(policy(...Array.from({length:25},(_,i)=>({...program.rules[0],id:'r'+i})))),/invalid program/);
});

test('policy-only version changes production memory selection without adding prompt guidance or changing images',()=>{
  const a=populate(start()),b=populate(start(cfg()));
  const archive=structuredClone(b.memory.state);
  const before=a.context('solver'),after=b.context('solver');
  assert.notDeepEqual(after.payload.memory.map(m=>m.id),before.payload.memory.map(m=>m.id));
  assert.deepEqual(after.payload.memory.map(m=>m.id).sort(),before.payload.memory.map(m=>m.id).sort());
  for(const row of after.payload.memory)assert.deepEqual(row,before.payload.memory.find(m=>m.id===row.id));
  assert.equal(after.payload.collaboration,undefined);assert.equal(after.system,before.system);
  assert.deepEqual(after.images,before.images);assert.deepEqual(b.memory.state,archive);
  assert.ok(b.state.events.some(e=>e.type==='execution_policy_decision'&&e.target==='memory'&&e.changed&&e.enforced));
  assert.deepEqual(a.schedule(),b.schedule());
});

test('shadow and an empty program preserve complete native role requests and schedules',()=>{
  const a=populate(start()),b=populate(start(cfg(program,'shadow'))),c=populate(start(cfg(policy())));
  for(const role of ['solver','planner','monitor','converter','critic']) {
    assert.deepEqual(b.context(role),a.context(role),role+' shadow');
    assert.deepEqual(c.context(role),a.context(role),role+' empty');
  }
  assert.deepEqual(b.schedule(),a.schedule());
  assert.ok(b.state.events.some(e=>e.type==='execution_policy_decision'&&e.changed&&!e.enforced));
  a.plannerContract=b.plannerContract=true;
  assert.deepEqual(b.context('planner','contract'),a.context('planner','contract'));
});

test('conditional branches execute on current state and preserve pinned/disputed memory positions',()=>{
  const p=policy(rule('memory',{any:[atom('record.text','contains','priority'),atom('record.query_overlap','gte',2)]},
    {priority:5},{all:[atom('context.role','eq','solver'),{not:atom('context.has_pending_recovery','eq',true)}]}));
  const records=[{id:'M1',condition:'ordinary'},{id:'M2',condition:'disputed',disputed:true},
    {id:'M3',condition:'ordinary'},{id:'M4',condition:'priority'}];
  const input={target:'memory',records,context:{role:'solver',has_pending_recovery:false},pinned_ids:['M1']};
  assert.deepEqual(applyRuntimePolicy(p,input).records.map(r=>r.id),['M1','M2','M4','M3']);
  assert.deepEqual(applyRuntimePolicy(p,{...input,context:{role:'solver',has_pending_recovery:true}}).records,records);
});

test('information rules actually preserve selected complete records and source evidence under budget pressure',()=>{
  const records=[{text:'unresolved prerequisite',frame_id:'F1',evidence_ids:['E1']},
    {text:'unrelated past',frame_id:'F2',evidence_ids:['E2']},{text:'current visible',frame_id:'F3',evidence_ids:['E3']}];
  const p=policy(rule('information',atom('record.text','contains','unresolved prerequisite'),{priority:7,protect:true}));
  const result=applyRuntimePolicy(p,{target:'information',context:{},records,current_frame:'F3'});
  assert.equal(result.protected_keys.length,2);
  const payload={original_task:'x'.repeat(14000),obligations:[],planner:{},visual:{transitions:[]},memory:[],
    evidence:{E1:{text:'source'},E2:{text:'past'},E3:{text:'current'}},feedback:[]};
  const structured={facts:result.records,unresolved_issues:[],incomplete_plans:[],analysis_and_conclusions:[]};
  const output=solverContext(payload,structured,reserveMemories([],8000),{maxChars:12000,memoryChars:8000},{facts:result.protected_keys});
  assert.deepEqual(output.structured_context.facts.map(r=>r.frame_id),['F3','F1']);
  assert.ok(output.evidence.E1);assert.ok(output.evidence.E3);
  assert.equal(output.context_management.soft_overflow,true);assert.equal(records.length,3);
});

test('handoff routing and expiry affect only selected recipient and cannot erase current or disputed claims',()=>{
  const p=policy(rule('handoff',atom('record.age_steps','gte',2),{omit:true},atom('context.role','eq','solver')));
  const records=[{handoff_id:'H1',frame_id:'F1',route_id:'D1',step:1},
    {handoff_id:'H2',frame_id:'F4',route_id:'D1',step:1},
    {handoff_id:'H3',frame_id:'F1',route_id:'D1',step:1,disputed:true}];
  const input={target:'handoff',records,context:{role:'solver'},current_frame:'F4',route_id:'D1',step:4};
  assert.deepEqual(applyRuntimePolicy(p,input).records.map(r=>r.handoff_id),['H2','H3']);
  assert.deepEqual(applyRuntimePolicy(p,{...input,context:{role:'monitor'}}).records,records);
  assert.equal(records.length,3);
});

test('execution policy remains pinned across checkpoint restores and cannot weaken terminal proposal gate',()=>{
  const c=populate(start(cfg())),snapshot=c.snapshot();
  assert.throws(()=>new SUZController({...options,state:snapshot,collaborationEvolution:cfg(policy())}),/pinned/);
  const restored=new SUZController({...options,state:structuredClone(snapshot),collaborationEvolution:cfg()});
  restored.restoreFrames(snapshot.frames.map(f=>({...f,base64})));
  assert.deepEqual(restored.context('solver'),c.context('solver'));
  assert.deepEqual(c.propose({actions:['DONE'],description:'unverified completion'}),{allowed:false,review_required:true});
});

test('budget pressure cannot displace a baseline-visible disputed memory with a longer prioritized record',()=>{
  const c=populate(start(cfg()));
  // Controlled synthetic records stress whole-record packing independently of model prose.
  c.memory.state.items.find(m=>m.id==='M2').disputed={reason:'current contradiction'};
  c.memory.state.items.find(m=>m.id==='M1').condition+=' '+('extra detail '.repeat(80));
  c.contextBudget={maxChars:24000,memoryChars:1500};
  const native=new SUZController({...options,state:{...c.snapshot(),collaborationEvolution:cfg(null)},collaborationEvolution:cfg(null)});
  native.restoreFrames(c.snapshot().frames.map(f=>({...f,base64})));
  const a=native.context('solver'),b=c.context('solver');
  assert.ok(a.payload.memory.some(m=>m.id==='M2'));
  assert.ok(b.payload.memory.some(m=>m.id==='M2'));
  assert.ok(b.payload.memory.some(m=>m.id==='M3'),'current observation remains present');
  assert.ok(!b.payload.memory.some(m=>m.id==='M1'),'long advice cannot consume mandatory reserve');
});

test('policy changes actual structured context and budget retention with no shared experiences',()=>{
  const p=policy(rule('information',atom('record.text','contains','save prerequisite'),{priority:8,protect:true}));
  const native=start(),candidate=start(cfg(p));
  for(const c of [native,candidate])for(let n=1;n<=4;n++) {
    action(c);const ctx=c.context('converter');
    c.apply('converter',{current_state:{frame_id:c.state.current,app:'editor',surface:'report document',visible_facts:['Editor visible'],unknowns:[]},
      transitions:Object.entries(ctx.payload.evidence).map(([id,e])=>({evidence_id:id,before_frame_id:e.frame_ids[0],after_frame_id:e.frame_ids[1],
        operation:'Inspect report editor',observed_changes:[id==='E1'?'save prerequisite visible':'unrelated pane'],unchanged:[],unknowns:[]})),
      segments:Object.keys(ctx.payload.evidence).map(id=>({summary:'Interface inspection',evidence_ids:[id]}))});
  }
  const before=native.context('solver'),after=candidate.context('solver');
  assert.notDeepEqual(after.payload.structured_context.facts,before.payload.structured_context.facts);
  assert.deepEqual(after.payload.structured_context.facts.map(JSON.stringify).sort(),before.payload.structured_context.facts.map(JSON.stringify).sort());
  assert.deepEqual(after.images,before.images);assert.equal(after.system,before.system);
  assert.equal(after.payload.collaboration,undefined);
  assert.ok(candidate.state.events.some(e=>e.type==='execution_policy_decision'&&e.target==='information'&&e.changed));
});

test('accepted handoff expires for Solver by program while pending rechecks and source audit remain',()=>{
  const content={condition:'Save route requires an inspection',avoid_when:'All requirements already observed',lesson:'Share actual inspection status',
    roles:{planner:'Name the missing prerequisite',solver:'Inspect the prerequisite',monitor:'Report observed status'},signals:['save']};
  const experience={id:experienceId(content),...content};
  const p=policy(rule('handoff',atom('record.age_steps','gte',1),{omit:true},atom('context.role','eq','solver')));
  const c=start(cfg(p,'enforce',[experience]));action(c);c.context('monitor');
  const id=c.state.recent.at(-1);
  c.apply('monitor',{verdict:'uncertain',reason:'Need further inspection',evidence_ids:[id],memories:[],
    latest_action:{evidence_id:id,outcome:'uncertain',reason:'Inspection incomplete',next_step:'Inspect prerequisite'},
    collaboration_review:[{experience_id:experience.id,decision:'apply',reason:'Current observation supports this inspection',handoff:'Inspection done; continue verification',evidence_ids:[id]}]});
  const monitorHandoff=c.state.collaboration.handoffs.find(h=>h.role==='monitor');
  assert.equal(monitorHandoff.step,1);
  action(c);const solver=c.context('solver'),planner=c.context('planner');
  assert.ok(!solver.payload.collaboration.incoming_handoffs.some(h=>h.handoff_id===monitorHandoff.handoff_id));
  assert.ok(solver.payload.collaboration.incoming_handoffs.some(h=>h.decision==='recheck'));
  assert.ok(planner.payload.collaboration.incoming_handoffs.some(h=>h.handoff_id===monitorHandoff.handoff_id));
  assert.ok(c.state.collaboration.handoffs.some(h=>h.handoff_id===monitorHandoff.handoff_id));
});

test('same-frame recovery and switching away then back remove old error predicates',()=>{
  const c=start(cfg());
  c.state.activeRoleErrors.planner={step:c.state.step,reason:'missing evidence'};
  c.event('role_unavailable',{role:'planner',reason:'missing evidence'});
  assert.match(runtimePolicyContext(c,'solver').error,/missing evidence/);
  c.event('role_applied',{role:'planner'});
  assert.equal(runtimePolicyContext(c,'solver').error,'');
  c.event('role_unavailable',{role:'planner',reason:'missing evidence'});
  assert.match(runtimePolicyContext(c,'solver').error,/missing evidence/);
  c.event('semantic_route_selected',{from:'D1',to:'D2'});
  c.event('semantic_route_selected',{from:'D2',to:'D1'});
  assert.equal(runtimePolicyContext(c,'solver').error,'');
});

test('handoff reprioritization cannot evict baseline-visible unresolved/current claims under context pressure',()=>{
  const experiences=[0,1,2].map(n=>{
    const content={condition:'Save inspection '+n,avoid_when:'Already checked',lesson:'Inspect prerequisites',
      roles:{planner:'Inspect prerequisites',solver:'Inspect prerequisites',monitor:'Inspect prerequisites'},signals:['save']};
    return {id:experienceId(content),...content};
  });
  const p=policy(rule('handoff',atom('record.source_role','eq','monitor'),{priority:10}));
  const c=start(cfg(p,'enforce',experiences));
  const rows=experiences.flatMap((e,n)=>[{handoff_id:'old'+n,experience_id:e.id,role:'monitor',frame_id:'F-old',route_id:'D1',
    decision:'apply',reason:'Prior inspection',handoff:'historical '.repeat(100),evidence_ids:[]},
    {handoff_id:'pending'+n,experience_id:e.id,role:'planner',frame_id:c.state.current,route_id:'D1',
    decision:'recheck',reason:'Pending check',handoff:'unresolved '.repeat(100),evidence_ids:[]}]);
  c.state.collaboration.handoffs=[...rows.filter(r=>r.role==='monitor'),...rows.filter(r=>r.role==='planner')];
  const plain=validateCollaborationConfig(cfg(null,'enforce',experiences)),saved=c.snapshot();saved.collaborationEvolution=plain;
  const native=new SUZController({...options,state:saved,collaborationEvolution:plain});
  native.restoreFrames(saved.frames.map(f=>({...f,base64})));
  const a=native.context('solver').payload.collaboration,b=c.context('solver').payload.collaboration;
  assert.ok(a.incoming_handoffs.some(h=>h.decision==='recheck'));
  const kept=new Set(b.incoming_handoffs.map(h=>h.handoff_id));
  for(const h of a.incoming_handoffs.filter(h=>h.decision==='recheck'))assert.ok(kept.has(h.handoff_id));
  assert.ok(JSON.stringify(b).length<=6000);
});

test('age predicates reject unsupported memory/information targets including nested expressions',()=>{
  for(const target of ['memory','information'])assert.throws(()=>validateRuntimePolicy(policy(rule(target,
    {all:[{not:atom('record.age_steps','gte',2)}]},{priority:1}))),/age_steps is supported only for handoffs/);
  const p=policy(rule('handoff',atom('record.age_steps','gte',1),{omit:true}));
  const row={handoff_id:'legacy',frame_id:'F1',route_id:'D1',decision:'apply'};
  const result=applyRuntimePolicy(p,{target:'handoff',context:{},records:[row],current_frame:'F2',route_id:'D1',step:10});
  assert.deepEqual(result.records,[row],'unknown old handoff age cannot imply elapsed steps');
});

test('handoff rule receives actual context stage and changes routing only at the matched stage',()=>{
  const content={condition:'Save route requires inspection',avoid_when:'Already checked',lesson:'Share inspection status',
    roles:{planner:'Inspect prerequisite',solver:'Inspect prerequisite',monitor:'Inspect prerequisite'},signals:['save']};
  const experience={id:experienceId(content),...content};
  const p=policy(rule('handoff',{all:[]},{omit:true},atom('context.stage','eq','verification')));
  const c=start(cfg(p,'enforce',[experience]));
  c.state.collaboration.handoffs=[{handoff_id:'stage-scoped',experience_id:experience.id,role:'monitor',
    frame_id:'F-old',route_id:'D1',decision:'apply',reason:'Prior inspection',handoff:'Prior observed state',evidence_ids:[]}];
  const normal=c.context('solver'),scoped=c.context('solver','verification');
  assert.equal(normal.payload.collaboration.incoming_handoffs.length,1);
  assert.equal(scoped.payload.collaboration.incoming_handoffs.length,0);
  assert.equal(c.state.collaboration.handoffs.length,1);
});
