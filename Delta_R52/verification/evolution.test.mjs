import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {project} from '../src/route-observation.mjs';
import {advance} from '../src/route-evolution.mjs';
import {policy} from '../src/route-policy.mjs';

const config={semanticPlannerEnabled:true,explorationEnabled:true,semanticRouteWindow:12,semanticPlannerCooldown:4};
const scope='sha256:'+'a'.repeat(64), next='sha256:'+'b'.repeat(64);
const pytest={tool:'bash',command:'PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=src python -m pytest -q tests',exitCode:0,clean:true,stdout:'... [100%]\n4 passed, 68 deselected in 0.19s\n'};
function fixture(){
  const p=new SemanticPlanner(config);
  let clock=0;
  const evidence={};
  for(const id of ['D1','D2'])p.state.routes.push({id,executions:0,reviewed_at:0,complete_observations:0,public_checks:0,evidence_ids_observed:[],status:'ready'});
  const choose=(id='D1',source='planner')=>p.select(id,clock,{source});
  choose();
  function observe(patch={}){
    clock++;
    const callId='A'+clock,id='E'+clock,key=String(clock);
    const r={id,callId,key,tool:'read',complete:true,executed:true,stdout:key,stderr:'',before:scope,after:scope,...patch};
    p.dispatch({name:r.tool,callId,arguments:{command:r.command??''}});
    evidence[id]=r;
    p.observe(r);
    return id;
  }
  function tick(background=false){
    p.tick({state:{active:false}},evidence,[],clock,background);
    if(p.due(clock))p.started(clock,background);
    return p.state.pending;
  }
  function inspect(n){for(let i=0;i<n;i++){observe();tick();}}
  return {p,tick,choose,observe,inspect,evidence};
}

test('critic and monitor are intact; changes are confined to planner, solver hook and workspace',()=>{
  const old=new URL('../../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source/',import.meta.url);
  const names=readdirSync(old).filter(x=>x.endsWith('.mjs'));
  assert.equal(names.length,44);
  const changed=names.filter(n=>!readFileSync(new URL(n,old)).equals(readFileSync(new URL('../src/'+n,import.meta.url))));
  assert.deepEqual(changed.sort(),['full-integration.mjs','plugin.mjs','semantic-planner.mjs','workspace.mjs']);
  const original=readFileSync(new URL('full-integration.mjs',old),'utf8');
  assert.equal(readFileSync(new URL('../src/full-integration.mjs',import.meta.url),'utf8'),
    original.replace('planner.tick(e.policy,s.evidence,e.full.clock.state.controls,clock);',
      'const background=e.full.jobs.active().length>0;\n    planner.tick(e.policy,s.evidence,e.full.clock.state.controls,clock,background);')
      .replace('planner.started(clock);','planner.started(clock,background);'));
});
const failing={...pytest,key:'test-a',exitCode:1,failureObserved:true,clean:false,stdout:'1 failed in 0.1s'};
test('short trajectories update an actual continuation before a second planning call',()=>{
  const {p,tick,observe}=fixture();
  observe(failing);tick();observe({tool:'edit',after:next});tick();
  observe({...pytest,key:'test-a',before:next,after:next});
  assert.equal(tick(),null);
  tick();tick();
  const updates=p.drain().filter(e=>e.event==='r5_policy_update');
  assert.equal(updates.length,1);assert.equal(updates[0].action,'stay');
  assert.equal(updates[0].context,'diagnosis');assert.equal(updates[0].reward,1);
  assert.equal(p.state.calls,0);
});
test('quiet pytest feedback is local, not acceptance; shell success alone earns nothing',()=>{
  const r={...pytest,executed:true,complete:true,checkStatus:'unknown'};
  assert.equal(project(r).test,'pass');assert.equal(r.checkStatus,'unknown');
  for(const patch of [{exitCode:1},{suspect:true},{clean:false},{complete:false},{nativeToolError:true},
    {command:'echo "1 passed in 0.21s"'},{command:'pytest | cat'},{command:'pytest; echo'},
    {stdout:'1 skipped in 0.52s'},{stdout:'1 failed, 2 passed in 0.1s'},{stdout:'1 passed in 0.2s\nTraceback'}])
    assert.notEqual(project({...r,...patch}).test,'pass');
});
test('native solver choices become a learned replan at step 8, planner can still continue',()=>{
  const {p,tick,choose,inspect,observe}=fixture();
  inspect(4);for(let i=1;i<=3;i++){observe({stdout:String(i)});tick();}assert.equal(p.state.pending,null);
  observe({stdout:'4'});const t=tick();
  assert.equal(t.kind,'route_window');assert.equal(t.exploration_preference.action,'switch');
  choose('D1');assert.equal(p.state.r5.turn.adopted,false);
  inspect(8);assert.equal(p.state.pending,null);
  assert.equal(p.drain().filter(e=>e.event==='r5_review_advanced').length,1);
});
test('a matching selection is not a completed action; the same revision must execute',()=>{
  const {p,choose,inspect,observe,tick}=fixture();
  inspect(4);for(let i=1;i<=4;i++){observe({stdout:String(i)});tick();}choose('D2');
  assert.equal(p.state.r5.turn.adopted,true);assert.equal(p.state.r5.turn.executed,false);
  p.dispatch({name:'bash',callId:'kz-critic-check-2',arguments:{}});
  p.observe({callId:'kz-critic-check-2',executed:true,complete:true});
  p.evolution.receipt({route:'D2',revision:1},{id:'stale',tool:'read',complete:true,executed:true,before:scope,after:scope});
  assert.equal(p.state.r5.turn.executed,false);
  observe();observe();assert.equal(p.drain().filter(e=>e.event==='r5_executed'&&e.adopted).length,1);
});
test('stale binding is isolated but running jobs and current unresolved actions defer',()=>{
  const {p,inspect,observe,tick}=fixture();
  p.state.bindings.late={revision:0,route:'D1'};
  inspect(4);for(let i=1;i<=3;i++){observe({stdout:String(i)});tick();}observe({stdout:'4'});
  assert.equal(tick(true),null);
  p.state.bindings.live={revision:1,route:'D1'};
  assert.equal(tick(),null);
  delete p.state.bindings.live;
  assert.equal(tick().kind,'route_window');
});
test('edit, bad receipt, unknown scope and a pass reset a local streak; suffix can recover',()=>{
  for(const patch of [{tool:'edit',after:next},{complete:false},{nativeToolError:true},{before:'unknown',after:'unknown'},pytest]){
    const {p,inspect,observe,tick}=fixture();
    inspect(3);observe(patch);tick();
    for(let i=0;i<5;i++){
      observe({key:String(i%2),stdout:String(i%2)});
      const decision=tick();
      if(i<4)assert.equal(decision,null);
    }
    assert.equal(p.state.pending.kind,'route_window');
    assert.equal(p.drain().filter(e=>e.event==='r5_review_advanced').length,1);
  }
});
test('one isolated observation cannot cause a forced choice or cross-task update',()=>{
  const {p,tick,observe}=fixture();
  observe({...pytest});tick();
  assert.deepEqual(p.state.r5.scores,{});
  assert.deepEqual(fixture().p.state.r5.scores,{});
});
test('a real Monitor alert keeps strict priority; progress suppresses a premature replan',()=>{
  for(const verdict of ['progress','necessary_retry','stalled']){
    const {p,inspect,observe,evidence,tick}=fixture();
    inspect(4);for(let i=1;i<=3;i++){observe({stdout:String(i)});tick();}observe({stdout:'4'});
    p.monitor({verdict,evidence_ids:['E7','E8']},evidence);
    const trigger=tick();
    if(verdict==='stalled'){
      assert.equal(trigger.kind,'monitor_stalled');assert.equal(trigger.exploration_preference,undefined);
    }else assert.equal(trigger,null);
    assert.equal(p.drain().some(e=>e.event==='r5_review_advanced'),false);
  }
});
test('mixed-revision alerts do not train a new action',()=>{
  const {p,tick,observe,inspect}=fixture();
  inspect(4);observe();
  p.queue('failed_check_loop',['E2','E5']);tick();
  assert.equal(p.drain().some(e=>e.event==='r5_policy_update'),false);
});
test('a delayed check stays linked after checkpoint restoration and policy mismatch fails',()=>{
  const {p,observe,tick}=fixture();
  observe(failing);tick();observe({tool:'edit',after:next});tick();
  const saved=structuredClone(p.state),q=new SemanticPlanner(config,saved);
  q.dispatch({name:'bash',arguments:pytest,callId:'job'});
  q.observe({...pytest,key:'test-a',before:next,after:next,executed:true,complete:true,key:'test-a',id:'E3',callId:'job'});
  q.tick({state:{active:false}},{},[],2);
  assert.equal(q.state.r5.scores.diagnosis.stay,1);
  saved.r5.policy='wrong';assert.throws(()=>new SemanticPlanner(config,saved),/policy changed/);
});
test('earlier repetition is not inferred from a different scope or a pending job',()=>{
  const rows=Array.from({length:5},(_,i)=>({tool:'read',executed:true,complete:true,known:true,key:'k'+i%2,result:'a',scope:'a'}));
  const x={rows,count:5,window:12,pending:false};
  assert(advance(policy.rule,x));assert(!advance(policy.rule,{...x,pending:true}));
  rows[3].scope='b';assert(!advance(policy.rule,x));
});
test('novel reads choose an in-route observation at most once, no negative credit or replan',()=>{
  const {p,inspect,observe,tick}=fixture();
  inspect(8);
  assert.equal(p.state.pending,null);
  assert.equal(p.evolution.probe({pending:true}),undefined);
  assert.equal(p.evolution.probe({}).action,'distinguish');
  assert.equal(p.evolution.probe({}),undefined);
  assert.deepEqual(p.state.r5.scores,{});
  observe();tick();
  assert.equal(p.drain().filter(e=>e.event==='r52_next_action').length,1);
});
test('history changes probe timing on a subsequent read streak, frozen controller unchanged',()=>{
  for(const fixed of [false,true]){
    const {p,inspect,observe,tick}=fixture();
    p.evolution.p={...policy,fixed};
    inspect(2);observe({tool:'bash',command:'python inspect.py'});tick();
    inspect(policy.inspection.span-1);
    assert.equal(p.evolution.probe({})?.action,fixed?undefined:'distinguish');
    assert.equal(p.state.pending,null);
  }
});
test('only a credited repair can switch falsification into transfer',()=>{
  for(const variant of ['same','first','other','fixed','nochange']){
    const {p,tick,observe}=fixture();
    p.evolution.p={...policy,fixed:variant==='fixed'};
    if(variant!=='first'){observe(failing);tick();}
    const after=variant==='nochange'?scope:next;
    observe({tool:'edit',after});tick();
    observe({...pytest,before:after,after,key:variant==='other'?'test-b':'test-a'});tick();
    const suggestion=p.evolution.probe({});
    assert.equal(suggestion?.action,variant==='same'?'transfer':variant==='nochange'?undefined:'falsify');
    assert.equal(p.drain().filter(e=>e.event==='r5_policy_update').length,variant==='same'?1:0);
  }
});
test('a successful test A never biases the diagnosis of failure B',()=>{
  const {p,tick,observe}=fixture();
  observe(failing);tick();observe({tool:'edit',after:next});tick();
  observe({...pytest,key:'test-a',before:next,after:next});tick();
  observe({...failing,key:'test-b',before:next,after:next});
  p.queue('route_window',['E4']);
  assert.equal(tick().exploration_preference,undefined);
  assert.equal(p.evolution.probe({}),undefined);
});
test('follow-up differentiates an unexposed behavior from a missing check, no extra turn',()=>{
  for(const checks of [0,1]){
    const {p,inspect}=fixture();
    inspect(2);
    const opts={review:true,checks,followup:true};
    assert.equal(p.evolution.probe({...opts,followup:false}),undefined);
    assert.equal(p.evolution.probe(opts).action,checks?'expose':'ground');
    assert.equal(p.evolution.probe(opts),undefined);
    assert.equal(p.state.calls,0);
  }
});
