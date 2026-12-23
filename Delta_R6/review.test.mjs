import test from 'node:test';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../Delta_R52/src/semantic-planner.mjs';
import {afterReview, reviewOpportunity} from './review.mjs';

process.env.HLD_PLANNER_PROTOCOL = '3';
const config = {semanticPlannerEnabled:true, explorationEnabled:true, semanticRouteWindow:12,
  semanticPlannerCooldown:4, semanticMaxRoutes:12};
const evaluation = suitability => ({suitability,disposition:'retain',reason:'supported by current data'});
function fixture(review = true) {
  const p = new SemanticPlanner(config);
  const f = {scope:'sha256:abc',evidence:{},evidenceNext:1,critic:{rounds:0}};
  const e = {full:{state:f,planner:p},policy:{state:{active:false}}};
  const events = [];
  const emit = (event,detail) => events.push({event,...detail});
  p.queue('initial');
  p.started(0);
  p.accept({task_model:{problem:'case',environment:'workspace',unknowns:[]},
    existing_evaluations:{},reason:'first plan',
    new_routes:['client','server'].map((target,i) => ({target,hypothesis:'fault in '+target,
      mechanism:'probe '+target,steps:['read','check'],progress_signal:'reproduced',
      abandon_when:'contradiction',evidence_ids:[],evaluation:evaluation(i ? 0.4 : 0.8)}))},{},0);
  p.state.trainingDecision = {review,action:'contrast'};
  function observe(key,patch={}) {
    const id='E'+f.evidenceNext++, callId='call-'+id;
    const raw={key,id,callId,executed:true,complete:true,tool:'read',before:f.scope,after:f.scope,
      stdout:key,stderr:'',...patch};
    e.full.planner.dispatch({callId,name:raw.tool,arguments:{command:raw.command}});
    f.evidence[id]=raw;
    f.scope=raw.after;
    e.full.planner.observe(raw);
  }
  function tick(background=false) {
    const clock=f.evidenceNext-1;
    e.full.planner.tick(e.policy,f.evidence,[],clock,background);
    return reviewOpportunity(e,clock,background,emit);
  }
  function repeat(keys='abab') {
    let requested;
    for (const key of keys) { observe(key); requested=tick(); }
    return requested;
  }
  return {e,p,f,emit,events,observe,tick,repeat};
}

for (const action of ['stay','switch']) test('native planner can '+action+' and actual execution is separate',()=>{
  const {e,p,f,emit,events,tick,repeat}=fixture();
  assert.equal(repeat(),true);
  assert.equal(p.due(4),true);
  assert.equal(p.state.pending.kind,'route_window');
  assert.deepEqual(p.state.pending.evidence_ids,['E1','E2','E3','E4']);
  assert.equal(tick(),false);
  p.started(4);
  p.accept({new_routes:[],existing_evaluations:{D1:evaluation(0.6),D2:evaluation(action==='stay' ? 0.4 : 0.9)},
    reason:'reviewed',contrast:{dimension:'target',reason:'different boundary'}},f.evidence,4);
  afterReview(e,emit);
  afterReview(e,emit);
  assert.deepEqual(events.map(x=>x.event),['r6_review_opportunity','r6_review_requested','r6_review_outcome']);
  assert.equal(events.at(-1).action,action);
  assert.equal(events.at(-1).accepted,true);
  e.full.planner=new SemanticPlanner(config,structuredClone(p.state));
  assert.equal(repeat(),false);
  assert.equal(events.length,4);
  assert.equal(events.at(-1).event,'r6_review_executed');
  assert.equal(events.at(-1).evidence_id,'E5');
  assert.equal(events.at(-1).to,action==='stay'?'D1':'D2');
});

test('repeated failed execution and repeated observations on a three-step cycle',()=>{
  const {p,observe,tick,events}=fixture();
  for (const key of 'abcabc') {
    observe(key,key==='a'?{tool:'bash',command:'test x',failureObserved:true,exitCode:1}:{});
    tick();
  }
  assert.equal(p.state.pending.kind,'route_window');
  assert.equal(events.at(-1).reason,'repeated_failure_cycle');
  assert.equal(events.at(-1).period,3);
});

test('unavailable planner cannot earn a switch or retry the spent opportunity',()=>{
  const {p,e,emit,events,repeat}=fixture();
  repeat();
  p.started(4);
  p.unavailable('malformed',4);
  afterReview(e,emit);
  repeat();
  assert.equal(events.at(-1).action,'unavailable');
  assert.equal(events.at(-1).accepted,false);
  assert.equal(events.filter(x=>x.event==='r6_review_requested').length,1);
});

test('opt-in requires boolean true and preserves native repetition alarms',()=>{
  for (const enabled of [false,null,'true',0]) {
    const {p,repeat,events}=fixture(enabled);
    assert.equal(repeat(),false);
    assert.equal(events.length,0);
    assert.equal(p.state.pending,null);
    assert.ok(!('r6Seen' in p.state));
  }
  const {p,repeat}=fixture();
  assert.equal(repeat('aaaa'),false);
  assert.equal(p.state.pending.kind,'repeated_observation_loop');
  assert.ok(!('r6_anchor' in p.state.pending));
});

test('new information, progress, incomplete or changing scope never request review',()=>{
  const fresh=fixture();
  assert.equal(fresh.repeat('abcdabcd'),false);
  for (const patch of [{stdout:'new'}, {complete:false},{nativeToolError:true},{jobStage:'final'},
    {after:'sha256:edited'},{checkStatus:'public_check_passed'},{tool:'write'},
    {rawHashes:{stdout:'different raw bytes'}}]) {
    const {observe,tick,repeat,events}=fixture();
    repeat('aba');
    observe('b',patch);
    assert.equal(tick(),false);
    assert.equal(events.length,0);
  }
});

test('native pending, cooldown, live actions and review guards cannot replay stale triggers',()=>{
  for (const [guard,reason] of [
    [({p})=>p.queue('route_window',['E1']),'native_pending'],
    [({p})=>{p.state.lastAttemptClock=3;},'cooldown'],
    [({p})=>{p.state.protocolFailures=1;},'cooldown'],
    [({p})=>p.dispatch({callId:'live',name:'read',arguments:{}}),'unsettled_actions'],
    [({p})=>p.monitor({verdict:'progress',evidence_ids:['E4']},{}),'protected_progress'],
    [({f})=>{f.critic.rounds++;},'repair'],
    [({f})=>{f.evidenceNext++;},'superseded'],
    [null,'unsettled_actions']]) {
    const x=fixture();
    x.repeat('aba');
    x.observe('b');
    guard?.(x);
    assert.equal(x.tick(!guard),false);
    assert.equal(x.tick(),false);
    assert.equal(x.events.length,1);
    assert.equal(x.events[0].skip,reason);
  }
});
