import test from 'node:test';
import assert from 'node:assert/strict';
import {configuration,Policy} from '../src/policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {applyEvolution,plannerGuidance} from '../src/harness-step.mjs';
import {historyPage,appendPage} from '../src/history-review.mjs';
import {bootstrap} from '../evolution/cycle.mjs';
import {seedPolicy} from '../src/evolved-policy.mjs';
import {followThrough} from '../evolution/trials.mjs';
import {fitWindows,developmentWindows} from '../evolution/window-fit.mjs';
const {proposal,diagnostic}=bootstrap(), policy=proposal.policy;
const scope='sha256:'+'b'.repeat(64), unknown='unknown:incomplete_workspace_observation';
function planner(policy) {
  const cfg=configuration({monitorEnabled:false,semanticPlannerEnabled:true,reviewTimingPolicy:policy});
  const pl=new SemanticPlanner(cfg);
  pl.state.routes.push({id:'D1',executions:0,evidence_ids_observed:[],complete_observations:0},
    {id:'D2',status:'ready',evaluation:{disposition:'retain',suitability:.6}});
  pl.select('D1',0,{});
  return pl;
}
const row=i=>({id:'E'+i,callId:'c'+i,tool:'read',category:'read',executed:true,complete:true,
  before:scope,after:scope,key:'k'+i,observedTargets:['src'],stdout:'data '+i%4,semanticRoute:'D1'});
function schedule(policy,n=12,change=()=>({})) {
  const pl=planner(policy),obs={};
  for(let i=1;i<=n;i++) {
    const r={...row(i),...change(i)};
    pl.dispatch({callId:r.callId,name:r.tool});
    pl.observe(r);obs[r.id]=r;
  }
  pl.tick(new Policy(pl.config),obs,[],n);
  applyEvolution(pl,{scope:obs['E'+n].after,tools:n,clock:n,evidence:obs});
  return pl.state.pending;
}
test('native rule changes an already scheduled review, even after a batched window, and leaves shorter runs alone',()=>{
  assert.equal(schedule(policy,9),null);
  assert.equal(schedule(seedPolicy()).evolution.action,'review');
  for(const n of [12,14]) {
    const action=schedule(policy,n);
    assert.equal(action.evolution.action,'revisit');
    assert.equal(action.revisitId,'D2');
    assert.equal(action.windowSignals.repeatedReads,n-4);
    assert.match(plannerGuidance(action),/scheduled review/);
  }
});
test('a changed workspace, new pages, a passed check or partial content keeps the normal review',()=>{
  for(const change of [i=>({stdout:'data '+i}),i=>i===1?{before:'sha256:'+'c'.repeat(64)}:{},
    i=>i===4?{checkStatus:'public_check_passed'}:{},()=>({displayPartial:true}),
    ()=>({before:unknown,after:unknown})])
    assert.equal(schedule(policy,12,change).evolution.action,'review');
});
test('only trusted unknown labels support consecutive archive reads, with no native progress credit',()=>{
  for(const s of [unknown,'unknown:dynamic_command_state','unknown:interleaved_background_actions','unknown']) {
    const pl=planner(policy);
    for(let i=1;i<=4;i++) {
      const p=historyPage('E'+(1+i%2),0,'data','r'+i,s,{requests:i,tools:i});
      assert.deepEqual(appendPage([],p),[]);
      pl.observeHistory(p);
    }
    applyEvolution(pl,{scope:s,clock:4,tools:4,evidence:{}});
    assert.equal(Boolean(pl.state.pending),[unknown,'unknown:dynamic_command_state'].includes(s));
    assert.equal(pl.active().executions,0);
  }
});
test('a terminal empty result releases only its own binding without inventing evidence',()=>{
  const pl=planner(policy);
  for(const callId of ['a','b'])pl.dispatch({callId,name:'bash',arguments:{command:'pwd'}});
  pl.terminalUnknown('a');pl.terminalUnknown('a');
  assert.equal(pl.state.timing.gaps,1);
  assert.deepEqual(Object.keys(pl.state.bindings),['b']);
  pl.evaluateReviewTiming(pl.active(),{},4);
  assert.equal(pl.nativeOpportunity,undefined);
  pl.terminalUnknown('b');
  pl.evaluateReviewTiming(pl.active(),{},5);
  assert.deepEqual(pl.nativeOpportunity.rows,[]);
  assert.equal(pl.active().complete_observations,0);
  assert.equal(pl.active().executions,2);
});
test('unchanged first native read cannot qualify as an effective comparison',()=>{
  const a=row(5), prior=[row(1)];
  const events=[{event:'semantic_route_selected',from:'D1',to:'D1'},
    {event:'outcome',callId:a.callId,evidence:a},
    {event:'semantic_route_action',route_id:'D1',callId:a.callId},
    {event:'semantic_route_observation',route_id:'D1',callId:a.callId,complete:true,evidence_id:a.id}];
  assert.equal(followThrough(events,prior).repeated,1);
  assert.equal(followThrough(events,[]).repeated,0);
  assert.equal(followThrough(events,[{...prior[0],stdout:'new'}]).repeated,0);
});
test('thresholds use multiple independent tasks and disappear on negative evidence',()=>{
  const tr=developmentWindows(diagnostic);
  assert.equal(fitWindows(seedPolicy(),tr).edits.length,1);
  assert.equal(fitWindows(seedPolicy(),tr.filter(t=>t.task===tr[0].task)).edits.length,0);
  const control=tr.map(t=>({...t,windows:t.windows.map(w=>({...w,y:Array(6).fill([1,1])}))}));
  assert.equal(fitWindows(seedPolicy(),control).edits.length,0);
});
