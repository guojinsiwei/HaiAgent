import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {RouteEvolution,advance} from '../src/route-evolution.mjs';
import {policy} from '../src/route-policy.mjs';
import {fit} from '../evolution/fit.mjs';

const config={semanticPlannerEnabled:true,explorationEnabled:true,semanticRouteWindow:12,semanticPlannerCooldown:4};
const scope='sha256:'+'a'.repeat(64);
const file=f=>new URL(f,import.meta.url);
const forks=JSON.parse(readFileSync(file('../records/forks.json')));
function fixture(){
  let p=new SemanticPlanner(config),count=0;
  const evidence={};
  for(const id of ['D1','D2']) p.state.routes.push({id,executions:0,reviewed_at:0,complete_observations:0,public_checks:0,evidence_ids_observed:[],status:'ready'});
  function choose(id,source='planner'){p.select(id,count,{source});}
  choose('D1');
  function observe(n,patch={},repeat=false){
    for (let i=0;i<n;i++){
      count++;
      const callId='A'+count,id='E'+count,key=String(repeat?count%2:count);
      const r={id,callId,key,tool:'read',complete:true,executed:true,stdout:key,stderr:'',before:scope,after:scope,...patch};
      p.dispatch({name:r.tool,callId,arguments:{command:'pytest'}});
      evidence[id]=r;
      p.observe(r);
    }
    return 'E'+count;
  }
  function tick(){
    p.tick({state:{active:false}},evidence,[],count);
    if(p.due(count))p.started(count);
    return p.state.pending;
  }
  return {p,choose,observe,tick};
}

test('only the planner changes in the frozen 44 modules',()=>{
  const disk=dir=>Object.fromEntries(readdirSync(file(dir)).filter(n=>n.endsWith('.mjs')).sort().map(n=>[n,createHash('sha256').update(readFileSync(file(dir+n))).digest('hex')]));
  const old=disk('../../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source/'),next=disk('../src/');
  assert.equal(createHash('sha256').update(JSON.stringify(old)).digest('hex'),'5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6');
  assert.deepEqual(Object.keys(old).filter(n=>old[n]!==next[n]),['semantic-planner.mjs']);
  assert.deepEqual(Object.keys(next).filter(n=>!(n in old)),['route-evolution.mjs','route-policy.mjs']);
});
test('paired fitting is deterministic, rejects duplicates and withdraws a losing rule',()=>{
  assert.deepEqual(fit(forks).policy,policy);
  assert.throws(()=>fit([...forks,forks[0]]),/duplicate/);
  const changed=structuredClone(forks);
  changed[0].arms.review.outcome.reward=0;
  assert.equal(fit(changed).policy.rule,null);
  assert.equal(fit([]).policy.rule,null);
  for(const row of forks.filter(x=>x.arms)){
    for(const p of row.arms.continue.prefixes)assert.equal(advance(policy.rule,p),false);
  }
});
test('only a completed unchanged loop advances a periodic review once',()=>{
  const {p,tick,choose,observe}=fixture();
  observe(4,{},true);assert.equal(tick(),null);
  observe(1,{},true);assert.equal(tick().kind,'route_window');
  choose('D1');observe(5,{},true);assert.equal(tick(),null);
  assert.equal(p.drain().filter(e=>e.event==='r5_review_advanced').length,1);
});
test('uncertainty, edits, progress, and incomplete jobs keep original schedule',()=>{
  for(const r of [{before:'?'},{after:'changed'},{complete:false},{executed:false},{nativeToolError:true},
      {jobStage:'running'},{jobStage:'final'},{tool:'edit'},{checkStatus:'public_check_passed'}]){
    const {observe,tick}=fixture();observe(5,r,true);assert.equal(tick(),null);
  }
  const {observe,tick}=fixture();observe(9);assert.equal(tick(),null);
});
test('mandatory Monitor event outranks early review, decision contains no bias',()=>{
  const {p,observe,tick}=fixture();observe(5,{},true);
  p.queue('monitor_stalled',['E3','E4']);
  assert.deepEqual(tick(),{kind:'monitor_stalled',evidence_ids:['E3','E4']});
  assert.equal(p.state.r5.advanced,undefined);
});
test('an inspection cycle lowers the value of the actual action; planner can ignore advice',()=>{
  for(const [route,next] of [['D1','switch'],['D2','stay']]){
    const {p,tick,observe,choose}=fixture();
    observe(12);assert.equal(tick().exploration_preference,undefined);choose(route);
    observe(12);assert.equal(tick().exploration_preference.action,next);
    choose(route); // continuing is legal at this periodic review
    assert.equal(p.state.r5.turn.adopted,next==='stay');
    const fresh=fixture();assert.deepEqual(fresh.p.state.r5.scores,{});
  }
});
test('public check rewards chosen action but never forces review or completion',()=>{
  const {p,tick,observe,choose}=fixture();
  observe(12);tick();choose('D1');
  observe(11);observe(1,{tool:'bash',checkStatus:'public_check_passed',exitCode:0});
  assert.equal(tick().exploration_preference,undefined);
  assert.equal(p.state.r5.scores.inspection.stay,1);
  choose('D1');observe(12);assert.equal(tick().exploration_preference.action,'stay');
});
test('fallback, stale revision, checker and cancelled actions cannot receive adoption credit',()=>{
  const {p,tick,observe,choose}=fixture();
  observe(12);tick();choose('D1');observe(12);tick();choose('D2','fallback_last_evaluation');
  p.dispatch({callId:'kz-critic-check-1',name:'bash'});
  p.observe({callId:'kz-critic-check-1',complete:true,executed:true});
  p.evolution.receipt({revision:1,route:'D2'},{id:'late',complete:true,executed:true});
  assert.equal(p.state.r5.turn.executed,false);assert.equal(p.state.r5.turn.adopted,false);
  assert.throws(()=>new RouteEvolution(structuredClone(p.state.r5),{id:'other'},()=>{}),/policy changed/);
});
test('adoption is separate from actual execution and checkpoint resume is idempotent',()=>{
  const {p,tick,observe,choose}=fixture();
  observe(12);tick();choose('D1');observe(12);tick();choose('D2');
  assert.equal(p.state.r5.turn.adopted,true);assert.equal(p.state.r5.turn.executed,false);
  observe(2);const q=new SemanticPlanner(config,structuredClone(p.state));
  assert.equal(q.state.r5.turn.executed,true);
  assert.equal(p.drain().filter(e=>e.event==='r5_executed'&&e.adopted).length,1);
});
