import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtempDisposable, mkdir, writeFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import {tmpdir} from 'node:os';
import path from 'node:path';
import {fixedInput, policy, policyId} from '../src/fixed-profile.mjs';
import {configuration} from '../src/policy.mjs';
import {reviewTimingDecision} from '../src/review-timing.mjs';
import {decide, featuresFor} from '../src/evolved-policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {validateCostPolicy} from '../src/budget.mjs';
import tb2 from '../profiles/tb2-gpt.json' with {type:'json'};

const baseline = fileURLToPath(new URL('../profiles/incumbent.json',import.meta.url));
const config = configuration(fixedInput({},tmpdir(),{}));
test('fixed role profile, historical policy identity and separate TB2 budget',()=>{
  assert.deepEqual(policy,{version:8,stallThreshold:3,rules:[]});
  assert.equal(configuration().reviewTimingPolicy,policy);
  assert.equal(configuration().monitorEnabled,false);
  assert.equal(configuration().semanticPlannerEnabled,true);
  assert.equal(policyId,'3a655c393ae5724a4efaa79751d2b81e75671a2fe8842883308b97b57dfac9e4');
  assert.throws(()=>policy.rules.push({}));
  assert.equal(config.monitorEnabled,false);
  assert.equal(config.semanticPlannerEnabled && config.criticEnabled && config.explorationEnabled,true);
  assert.equal(config.semanticReconnaissanceSteps,3);
  assert.equal(config.semanticRouteWindow,12);
  assert.equal(config.shellReceipts,false);
  const host=fixedInput(tb2,tmpdir(),{});
  assert.equal(host.shellReceipts,true);
  assert.equal(host.costPolicy.limitCny,50);
  validateCostPolicy(host.costPolicy);
  assert.deepEqual([host.maxRequests,host.maxTools,host.wallSeconds],[400,600,7200]);
});

test('reject accidental arm, protocol, workflow, role or review-policy overrides',async()=>{
  await using dir=await mkdtempDisposable(path.join(tmpdir(),'delta2-pins-'));
  const workspace=path.join(dir.path,'work'), other=path.join(dir.path,'old.json');
  await mkdir(workspace);
  await writeFile(other,JSON.stringify({version:2,stallThreshold:3}));
  const run=(input={},env={})=>fixedInput(input,workspace,env);
  assert.deepEqual(run({deltaReviewPolicy:baseline},{DELTA_REVIEW_POLICY:baseline,
    DELTA_V8_POLICY_ID:policyId,HLD_PLANNER_PROTOCOL:'3',DELTA_TRIAL_ARM:'incumbent'}),run());
  for(const entry of [{monitorEnabled:true},{criticEnabled:false},{semanticPlannerEnabled:false},
    {explorationEnabled:false},{enabled:false},{full:false},{reviewTimingPolicy:null},
    {delta2Workflow:'old'},{deltaReviewPolicy:other}])assert.throws(()=>run(entry));
  for(const entry of [{DELTA_REVIEW_POLICY:other},{DELTA2_WORKFLOW:other},{DELTA_TRIAL_ARM:'challenger'},
    {HLD_PLANNER_PROTOCOL:'2'},{DELTA_MONITOR_ARM:'monitor-on'},{DELTA_V8_POLICY_ID:'stale'}])
    assert.throws(()=>run({deltaReviewPolicy:baseline},entry));
  await writeFile(other,JSON.stringify({...policy,rules:[{action:'contrast',
    when:[{feature:'history',op:'gte',value:1}]}]}));
  assert.throws(()=>run({deltaReviewPolicy:other}),/incumbent/);
  const inside=path.join(workspace,'accepted.json');
  await writeFile(inside,JSON.stringify(policy));
  assert.throws(()=>run({deltaReviewPolicy:inside}),/outside/);
});

test('route conditions postpone or advance review only for matching public tests',()=>{
  const route={id:'D1',progress_signal:'pytest tests/unit passes',abandon_when:'pytest tests/unit fails'};
  const row={id:'E1',key:'test',category:'test',tool:'bash',command:'pytest -q tests/unit',
    executed:true,complete:true,exitCode:0,clean:true,before:'sha256:x',after:'sha256:x',
    stdout:'==== 5 passed in 0.25s ====',stderr:''};
  const review=(change,n=12)=>reviewTimingDecision({policy,route,rows:[{...row,...change}],
    actionsSinceReview:n,window:12});
  assert.equal(review({}).reason,'route_condition_progress');
  assert.equal(review({}).action,'continue');
  assert.equal(review({command:'pytest tests/other'}).action,'review');
  const failed=review({exitCode:1,stdout:'==== 1 failed, 4 passed in 0.25s ===='},3);
  assert.equal(failed.reason,'route_condition_refuted');
  assert.equal(failed.action,'review');
});

test('repeated historical reads cannot install a learned intervention',()=>{
  for(const action of ['review','continue']){
    const features=featuresFor({actions:3,history:{repeats:5,pages:[{id:'E1'}]},
      signal:{action},alternatives:2});
    assert.deepEqual(decide(policy,features),{action,ruleIndex:-1});
  }
});

test('protocol 3 can keep a working route and switch after a refutation without Monitor',()=>{
  const planner=new SemanticPlanner(config);
  const grade=suitability=>({suitability,disposition:'retain',reason:'public checks available',evidence_ids:[]});
  const route=hypothesis=>({hypothesis,mechanism:'trace a minimal example',target:'parser',
    steps:['trace a small input','repair and run tests'],progress_signal:'pytest tests/unit passes',
    abandon_when:'pytest tests/unit fails',evidence_ids:[],evaluation:grade(.8)});
  const send=(kind,clock,body)=>{
    planner.queue(kind,[]);
    planner.accept({reason:'compare parser inputs',evidence_ids:[],existing_evaluations:{},...body},{},clock);
  };
  send('initial',1,{task_model:{problem:'parse a file',environment:'local',unknowns:[]},
    new_routes:[route('unexpected whitespace')]});
  assert.equal(planner.active().id,'D1');
  send('route_window',13,{new_routes:[],existing_evaluations:{D1:grade(.9)}});
  assert.equal(planner.active().id,'D1');
  send('route_window',25,{new_routes:[route('wrong file encoding')],existing_evaluations:{D1:grade(.1)},
    contrast:{dimension:'hypothesis',reason:'the whitespace check passed but decoding failed'}});
  assert.equal(planner.active().id,'D2');
  assert.equal(planner.state.switches,1);
  assert.equal(planner.drain().filter(x=>x.event==='semantic_route_switched').length,1);
});
