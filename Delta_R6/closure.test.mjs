import assert from 'node:assert/strict';
import {existsSync} from 'node:fs';
import test from 'node:test';
import {afterReview, reviewAdvice, reviewOpportunity, trackReceipt} from './closure.mjs';

const root=existsSync(new URL('./frozen_delta/semantic-planner.mjs',import.meta.url))
  ? './frozen_delta/' : '../Delta_R52/src/';
const {SemanticPlanner}=await import(root+'semantic-planner.mjs');
const {project}=await import(root+'route-observation.mjs');
process.env.HLD_PLANNER_PROTOCOL = '3';
const config = {semanticPlannerEnabled:true, explorationEnabled:true,
  semanticRouteWindow:12, semanticPlannerCooldown:4, semanticMaxRoutes:12};
const score = suitability => ({suitability, disposition:'retain', reason:'current public observations'});

// Exercise the actual route registry, cooldown, receipt binding and checkpoint restore.
// Only terminal receipts and the Planner's structured replies are supplied by the test.
function fixture() {
  const state = {scope:'sha256:abc', evidence:{}, evidenceNext:1, critic:{rounds:0}};
  const p = new SemanticPlanner(config);
  const e = {full:{state, planner:p}, policy:{state:{active:false}}};
  const log = [];
  const emit = (event, detail) => log.push({event,...structuredClone(detail)});
  const events = type => log.filter(x=>x.event==='r6_review_'+type);
  p.queue('initial');
  p.started(0);
  p.accept({task_model:{problem:'symptom',environment:'workspace',unknowns:[]},
    reason:'initial assessment',existing_evaluations:{},
    new_routes:['client','server'].map((target,i)=>({
      target,hypothesis:'fault in '+target,mechanism:'check '+target,
      steps:['inspect '+target,'test prediction'],progress_signal:'new result',
      abandon_when:'contradiction',evidence_ids:[],evaluation:score(i ? .4 : .8)
    }))},{},0);
  p.state.trainingDecision = {action:'native', review:true};
  const clock = () => state.evidenceNext-1;
  function step(key, patch={},background=false) {
    const id='E'+state.evidenceNext++, callId='call-'+id, planner=e.full.planner;
    const raw={id,callId,key,tool:'read',executed:true,complete:true,
      before:state.scope,after:state.scope,stdout:key,stderr:'',...patch};
    planner.dispatch({callId,name:raw.tool,arguments:{}});
    state.evidence[id]=raw;
    state.scope=raw.after;
    planner.observe(raw);
    for(const row of planner.drain())if(row.event.startsWith('r6_review_'))log.push(row);
    planner.tick(e.policy,state.evidence,[],clock(),false);
    return reviewOpportunity(e,clock(),background,emit);
  }
  function cycle() {
    for (const key of 'aba') assert.equal(step(key),false);
    assert.equal(step('b'),true);
    assert.equal(p.state.pending.r6_anchor,'E4');
    assert.equal(p.due(clock()),true);
  }
  function plan(action) {
    const planner=e.full.planner;
    assert.equal(planner.due(clock()),true);
    planner.started(clock());
    const answer={new_routes:[],existing_evaluations:{D1:score(.6),D2:score(action==='switch' ? .9 : .4)},
      reason:'compare the two components',evidence_ids:['E4'],
      contrast:{dimension:'target',reason:'test a different component'}};
    if (action==='invalid') {
      answer.existing_evaluations.D2.evidence_ids=['E9999'];
      assert.throws(()=>planner.accept(answer,state.evidence,clock()),/invalid route evaluation or evidence/);
      planner.unavailable('invalid route evaluation or evidence',clock());
    } else planner.accept(answer,state.evidence,clock());
    afterReview(e,emit);
  }
  const restore = () => {e.full.planner=new SemanticPlanner(config,structuredClone(e.full.planner.state));};
  return {e,p,emit,events,step,cycle,plan,restore,advice:()=>reviewAdvice(e,emit)};
}

for (const action of ['stay','switch']) test('same-anchor retry reaches Solver and first executed action once ('+action+')',()=>{
  const {e,p,events,step,cycle,plan,restore,advice}=fixture();
  cycle();
  plan('invalid');
  assert.equal(events('attempt_failed').length,1);
  assert.equal(events('outcome').length,0);
  assert.ok(!advice());
  assert.equal(p.state.pending.r6_anchor,'E4');
  // The native Planner keeps this pending trigger during exponential cooldown.
  for (const k of 'cdefghi') assert.equal(step(k),false);
  assert.equal(p.due(11),false);
  assert.equal(step('j'),false);
  assert.equal(p.state.pending.r6_anchor,'E4');
  restore();
  plan(action);
  const target=action==='stay' ? 'D1' : 'D2';
  assert.equal(e.full.planner.state.active,target);
  assert.equal(events('requested').length,1);
  assert.equal(events('outcome').length,1);
  const [outcome]=events('outcome');
  assert.equal(outcome.anchor,'E4');
  assert.equal(outcome.accepted,true);
  assert.equal(outcome.action,action);
  assert.equal(outcome.revision,2);
  assert.equal(outcome.to,target);
  const message=advice();
  assert.equal(typeof message,'string');
  assert.ok(message.trim());
  assert.equal(events('executed').length,0);
  assert.equal(events('feedback').length,0);
  restore();
  assert.ok(!advice());
  step('new-observation');
  step('more-data');
  assert.equal(events('executed').length,1);
  const [executed]=events('executed');
  assert.equal(executed.to,target);
  assert.equal(executed.evidence_id,'E13');
  assert.equal(executed.callId,'call-E13');
  assert.equal(events('delivered').length,1);
  assert.equal(events('feedback').length,1);
  assert.equal(events('feedback')[0].signal,'different_observation');
  assert.equal(events('feedback')[0].official_success_unknown,true);
});

test('an immediate decision only gets execution credit for a settled route receipt',()=>{
  const {events,step,cycle,plan,advice}=fixture();
  cycle();
  plan('switch');
  assert.equal(events('attempt_failed').length,0);
  assert.equal(events('outcome').length,1);
  assert.ok(advice()?.trim());
  step('partial',{complete:false});
  assert.equal(events('executed').length,0);
  step('settled');
  assert.equal(events('executed').length,1);
  assert.equal(events('executed')[0].evidence_id,'E6');
});

test('ordinary exploration and changed output do not trigger strict cycle review',()=>{
  const {step,events,advice}=fixture();
  for (const key of 'aba') step(key);
  assert.equal(step('b',{stdout:'a changed answer'}),false);
  assert.equal(events('requested').length,0);
  assert.ok(!advice());
});

test('a learned pattern changes scheduling for that pattern only',()=>{
  for (const [kind,keys] of [['revisit','abcdb'],['interleaved','abacb']]) {
    for (const enabled of [false,true]) {
      const {p,step,events}=fixture();
      if (enabled) p.state.trainingDecision.reviewKinds=['cycle',kind];
      for (const key of keys) step(key);
      assert.equal(events('requested').length,Number(enabled));
      if (enabled) assert.equal(events('requested')[0].kind,kind);
    }
  }
  const {p,step,events}=fixture();
  p.state.trainingDecision.reviewKinds=[];
  for (const key of 'abab') step(key);
  assert.equal(events('requested').length,0);
});

test('an unsettled anchor can be considered once after its background job ends',()=>{
  const {e,emit,step,events}=fixture();
  for (const k of 'aba') step(k);
  assert.equal(step('b',{},true),false);
  assert.equal(events('opportunity')[0].skip,'unsettled_actions');
  assert.equal(reviewOpportunity(e,4,true,emit),false);
  assert.equal(reviewOpportunity(e,4,false,emit),true);
  assert.equal(reviewOpportunity(e,4,false,emit),false);
  assert.equal(events('requested').length,1);
});

test('different route, stale revision and mismatched call never earn feedback',()=>{
  const {p,e,emit,step,cycle,plan,advice,events}=fixture();
  cycle();
  plan('stay');
  assert.ok(advice()?.trim());
  const binding={callId:'call-E5',route:'D1',revision:2};
  const raw={...e.full.state.evidence.E1,id:'E5',callId:binding.callId};
  const track=patch=>trackReceipt(p.state,{...binding,...patch},project(raw),raw,emit);
  track({route:'D2'});
  track({revision:1});
  track({callId:'stale'});
  assert.equal(events('executed').length,0);
  track({});
  step('a');
  step('b');
  assert.equal(events('feedback').length,0);
  step('a');
  assert.equal(events('executed').length,1);
  assert.equal(events('feedback').length,1);
  const [feedback]=events('feedback');
  assert.equal(feedback.signal,'repeat');
  assert.equal(feedback.steps,3);
  assert.equal(feedback.evidence_id,'E7');
});

test('past Critic rounds do not block a new cycle, actual repair does',()=>{
  for(const patch of [{},{local:{remaining:1}},{submissionFailure:{checks:[{}]}},
                       {submissionMissing:true},{delivery:{missing:['file']}}]){
    const {e,step,events}=fixture();
    step('a'); step('b');
    Object.assign(e.full.state,{critic:{rounds:2},submissionAdvisory:{nextEvidence:3}},patch);
    step('a');step('b');
    assert.equal(events('opportunity').length,0);
    for(const key of 'cdcd')step(key);
    assert.equal(events('requested').length,Object.keys(patch).length?0:1);
    if(!Object.keys(patch).length)
      assert.deepEqual(events('requested')[0].evidence_ids,['E5','E6','E7','E8']);
    else assert.equal(events('opportunity')[0].skip,'repair');
  }
});

test('a later native replan cannot inherit the failed review',()=>{
  const {e,p,emit,step,cycle,plan,events,advice}=fixture();
  cycle();
  plan('invalid');
  for (const key of 'cdefghij') step(key);
  p.queue('failed_check_loop',['E11','E12']);
  assert.ok(!p.state.pending.r6_anchor);
  // Native loop resolution must propose a genuinely new route. Use its built-in
  // fallback instead, which can switch to D2 without accepting a model answer.
  p.started(12);
  p.unavailable('unrelated native replan',12);
  afterReview(e,emit);
  assert.equal(p.state.active,'D2');
  assert.ok(!advice());
  step('post-fallback');
  assert.equal(events('outcome').filter(x=>x.accepted).length,0);
  assert.equal(events('executed').length,0);
});
