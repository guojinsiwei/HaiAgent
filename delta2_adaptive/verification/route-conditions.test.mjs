import test from 'node:test';
import assert from 'node:assert/strict';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {Policy,configuration, digest} from '../src/policy.mjs';
import {FullTask} from '../src/full-task.mjs';
import {reviewTimingDecision,routeReviewPolicy} from '../src/review-timing.mjs';
import {bindRouteChecks,monitorRouteCondition} from '../src/route-conditions.mjs';

const route = {id:'D1',target:'validation predictions',progress_signal:'A strictly lower dataset MSE with the current model.',abandon_when:'runtime ratio above 0.6'};
const dependencies = {'validate.py':'file:version','validation.csv':'file:data'};
const metric = {id:'E4',callId:'call4',key:'validator',tool:'bash',command:'python validate.py --dataset validation.csv',
  before:'sha256:workspace',after:'sha256:workspace',complete:true,executed:true,exitCode:0,clean:true,
  stdout:'baseline_mse=1.54338\nupdated_mse=0.67733',stderr:'',
  observedTargets:Object.keys(dependencies),dependenciesBefore:dependencies,dependenciesAfter:dependencies};
const review = (row, field='progress_signal') => ({verdict:field==='progress_signal'?'progress':'necessary_retry',evidence_ids:[row.id],
  route_condition:{field,route_id:'D1',revision:1,support:row.stdout.split('\n').map(quote=>({id:row.id,channel:'stdout',quote}))}});
const capture = (r,row, prior=[]) => monitorRouteCondition(route,1,r,{[row.id]:row},[...prior,row]);
const decide = (r,rows,routeAssessment,p=routeReviewPolicy,steps=12) =>
  reviewTimingDecision({policy:p,route:r,rows,actionsSinceReview:steps,window:12,routeAssessment});
const read = id => ({id,tool:'read',executed:true,complete:true,before:metric.after,after:metric.after});

test('grounded comparison changes periodic scheduling; the learned threshold controls the grace length',()=>{
  const fact=capture(review(metric),metric);
  assert.deepEqual(fact.measurement,{metric:'mse',prior:1.54338,value:0.67733,operator:'<',unit:'',subject:'validation.csv'});
  const rows=[metric,read('E5'),read('E6')];
  const early=decide(route,rows,fact,{version:2,stallThreshold:2});
  const fixed=decide(route,rows,fact);
  assert.deepEqual([early.action,early.fixedAction],['review','continue']);
  assert.deepEqual([fixed.action,fixed.legacyAction,fixed.reason],['continue','review','route_condition_progress']);
  assert.equal(decide(route,[...rows,{...read('E7'),tool:'edit'}],fact).action,'review');
  assert.equal(decide(route,rows,fact,routeReviewPolicy,24).action,'review');
});

test('a missing, unrelated, reversed, stale, ambiguous, unscoped or printed measurement is inconclusive',()=>{
  for (const patch of [{stdout:'bytes: 30'}, {stdout:'baseline_mse=0.4\nupdated_mse=0.9'},
    {stdout:'MSE=0.3\nMSE=0.4'},{stdout:'baseline_mse=2\nupdated_mse=3\ncandidate_mse=1'},
    {stdout:'updated_mse=0.4'}, {command:'python validate.py'}, {command:'echo baseline_mse=1'},
    {command:'cat validation.csv'}, {dependenciesAfter:{...dependencies,'validation.csv':'file:other'}},
    {complete:false},{shellStageCoverage:'unknown_composite_statuses'}]) {
    const row={...metric,...patch};
    assert.equal(capture(review(row),row), null,JSON.stringify(patch));
  }
  assert.equal(capture(review(metric),metric,[{...metric,id:'E1'}]),null);
  assert.equal(monitorRouteCondition(route,2,review(metric),{E4:metric},[metric]),null);
  assert.equal(monitorRouteCondition(route,1,review(metric),{E4:{stdout:'[excerpt]'}},[metric]),null);
  assert.equal(monitorRouteCondition({...route,target:'required holdout.csv'},1,review(metric),{E4:metric},[metric]),null);
  assert.equal(capture({verdict:'progress'},metric),null);
  assert.equal(decide({...route,progress_signal:'something else'},[metric],capture(review(metric),metric)).action,'review');
});

test('planner receives admitted optional Monitor claims; invalid claims preserve ordinary review and strong alarms',()=>{
  const planner=new SemanticPlanner(configuration({semanticPlannerEnabled:true,semanticRouteWindow:4,reviewTimingPolicy:routeReviewPolicy}));
  planner.state.routes.push({...route,executions:0,reviewed_at:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
  planner.select('D1',0,{});
  const evidence={};
  for (let n=1;n<=4;n++) {
    const row=n===4?metric:{...read('E'+n),key:'r'+n,callId:'c'+n};
    planner.dispatch({name:row.tool,callId:row.callId,arguments:{}});
    evidence[row.id]=row;planner.observe(row);
  }
  const policy={state:{active:false,episode:{serial:0}}};
  planner.tick(policy,evidence,[],4);
  assert.equal(planner.state.pending.kind,'route_window');
  planner.monitor(review(metric),evidence,evidence);
  planner.tick(policy,evidence,[],4);
  assert.equal(planner.state.pending,null);
  assert.ok(planner.drain().some(e=>e.event==='delta_review_timing' && e.reason==='route_condition_progress'));
  planner.monitor({verdict:'uncertain', evidence_ids:['E4']},evidence,evidence);
  planner.tick(policy,evidence,[],4);
  assert.equal(planner.state.pending.kind,'route_window');
  planner.queue('rejection_loop', ['R1','R2','R3']);
  planner.monitor(review(metric),evidence,evidence);
  planner.tick(policy,evidence,[],4);
  assert.equal(planner.state.pending.kind,'rejection_loop');
});

test('measured thresholds validate numerical direction, unit and sufficiency before early review',()=>{
  const check = stdout => {const row={...metric,stdout};return capture(review(row,'abandon_when'),row);};
  const high=check('runtime ratio: 0.73');
  assert.equal(high.field,'abandon_when');
  assert.equal(decide(route,[metric],high,routeReviewPolicy,4).reason,'route_condition_refuted');
  for (const line of ['runtime ratio: 0.51','runtime ratio: 0.6','runtime ratio: 0.73%','elapsed: 0.73'])
    assert.equal(check(line),null);
  const row={...metric,stdout:'runtime ratio: 0.73'};
  const conditional={...route,abandon_when:'runtime ratio above 0.6 and the candidate is invalid'};
  assert.equal(monitorRouteCondition(conditional,1,review(row,'abandon_when'),{E4:row},[row]),null);
});

test('exact public test scope and pre-existing goal definition bind either route condition',()=>{
  const testRoute={...route,progress_signal:'pytest tests/unit passes',abandon_when:'pytest tests/unit fails'};
  const unit={...metric,category:'test',command:'pytest -q tests/unit',stdout:'==== 5 passed in 0.25s ===='};
  assert.equal(decide(testRoute,[unit]).reason,'route_condition_progress');
  assert.equal(decide(testRoute,[{...unit,command:'pytest tests/other'}]).action,'review');
  const failed={...unit,id:'E5',exitCode:1,stdout:'==== 1 failed, 4 passed in 0.25s ===='};
  assert.equal(decide(testRoute,[failed],null,routeReviewPolicy,3).reason,'route_condition_refuted');
  const goalRoute={...route,progress_signal:'G2@1 passes'};
  const definition={verification:{arguments:{command:metric.command}}};
  bindRouteChecks(goalRoute,{G2:{revision:1,definition}});
  const scope=digest(['G2',1,definition]), hit={...metric,reviewChecks:[{scope,passed:true}]};
  assert.equal(decide(goalRoute,[hit]).routeCondition.source,'registered_public_goal');
  assert.equal(decide(goalRoute,[{...hit,reviewChecks:[{scope:'changed',passed:true}]}]).action,'review');
  assert.equal(decide({...route,progress_signal:'G2@1 passes'},[hit]).action,'review');
});

test('a predeclared route binds the registered goal revision at planning and reviews its real failed execution',()=>{
  const task=new FullTask({semanticPlannerEnabled:true,semanticRouteWindow:12,reviewTimingPolicy:routeReviewPolicy});
  const args={command:'pytest tests/parser.py'};
  task.goals.define({subgoal_plan:[{id:'G1',title:'parse public fixture',acceptance:'fixture is parsed',
    targets:['parser.py'],depends_on:[],verification:{arguments:args,stdout_contains:['public fixture passed']}}]});
  const planner=task.planner, policy=new Policy();
  planner.accept({task_model:{problem:'parse fixture',environment:'test suite',unknowns:[]},reason:'verify parser boundary',evidence_ids:[],
    routes:[{id:'D1',hypothesis:'a delimiter is missing',mechanism:'repair parser',target:'parser.py',
      progress_signal:'a decoded fixture',abandon_when:'G1@1 fails',steps:['inspect','verify'],evidence_ids:[]}],
    evaluations:[{route_id:'D1',suitability:1,disposition:'retain',reason:'testable',evidence_ids:[]}],
    selected_route_id:'D1'}, {},0,undefined,'1',task.goals.state.items);
  const call={name:'bash',callId:'run-1',arguments:args},targets={'parser.py':'file:version'};
  planner.dispatch(call);
  task.observe(call,{executed:true,complete:true,exitCode:1,stdout:'==== 1 failed in 0.10s ====',stderr:''},
    'sha256:current','sha256:current',targets,targets,policy,'raw');
  planner.tick(policy,task.state.evidence,[],1);
  assert.deepEqual(planner.state.pending,{kind:'route_window',evidence_ids:['E1']});
  assert.equal(planner.drain().find(e=>e.event==='delta_review_timing').routeCondition.source,'registered_public_goal');
});
