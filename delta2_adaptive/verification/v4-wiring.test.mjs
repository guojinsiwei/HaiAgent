import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {existsSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {homedir} from 'node:os';
import path from 'node:path';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {independentPolicies} from '../evolution/fork-selection.mjs';
import {timingExposure} from '../evolution/timing-receipts.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';

const {fixed,...independent}=independentPolicies;
const {read2}=independent;

test('the offline campaign plan separates three interventions and checks the held-out split before staging',()=>{
  const embedded=path.join(homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe');
  const python=process.env.PYTHON || (existsSync(embedded)?embedded:'python3');
  const script=fileURLToPath(new URL('../scripts/stage-tb2.py',import.meta.url));
  const output=execFileSync(python,['-B','-c',String.raw`
from pathlib import Path
from tempfile import TemporaryDirectory
import runpy,sys,json
m=runpy.run_path(sys.argv[1])
with TemporaryDirectory() as temp:
    root=Path(temp)
    def plan(spec,mode):
        spec={**spec,'sourceHash':'src'}
        m['write'](root/'paired-study.json',{**spec,'studyId':m['digest'](m['compact'](spec))})
        return m['plan'](root,mode,'src')['policies']
    dev={'tasks':['first','second'],'heldout':['third'],'policyFamily':'independent-v4'}
    policies=plan(dev,'develop-no-monitor')
    old=plan(dict(tasks=dev['tasks'],heldout=dev['heldout']),'develop-no-monitor')
    assert list(old)==['fixed','early','late']
    def validate(arm,policy,**changes):
        selection=dict(schema=3,selected=arm,selectedPolicy=policy,decision='promote',studyId='id',
                       developmentTasks=dev['tasks'],sourceHash='src',policyFamily=dev['policyFamily'],
                       selectionId='sel',heldout=dev['heldout'])
        m['write'](root/'selection.json',selection)
        spec=dict(tasks=dev['heldout'],excluded=dev['tasks'],developmentStudy='id',
                  selectionSha256=m['sha'](root/'selection.json'))
        return plan({**spec,**changes},'evolved-no-monitor')
    for arm in ('read2','read3','check2'):
        assert validate(arm,policies[arm])==dict(fixed=policies['fixed'],evolved=policies[arm])
    for policy,changes in [(policies['read3'],{}),(policies['read2'],dict(tasks=['fourth'])),
                           (dict(policies['read2'],failedChecks=2),{}),(policies['read2'],dict(policyFamily='other'))]:
        try: validate('read2',policy,**changes)
        except ValueError: pass
        else: raise AssertionError('invalid validation plan accepted')
    print(json.dumps(policies))
`,script],{encoding:'utf8'});
  assert.deepEqual(JSON.parse(output),independentPolicies);
});

test('the monitor-off entry point rejects a mislabeled, mixed or overridden treatment',async t=>{
  const entry=new URL('../scripts/monitor-ablation.mjs',import.meta.url);
  const mocks=new Map([
    ['node:fs','export const readFileSync=file=>file, writeFileSync=()=>{};'],
    ['/opt/hld-old/src/plugin.mjs','export const apply=()=>true,name="test",inject=[];']
  ]);
  const hook=registerHooks({resolve(specifier,context,next) {
    if (context.parentURL===entry.href && mocks.has(specifier))
      return {url:'data:text/javascript,'+encodeURIComponent(mocks.get(specifier)),shortCircuit:true};
    return next(specifier,context);
  }});
  const env=['DELTA_MONITOR_ARM','DELTA_REVIEW_POLICY','DELTA_TRIAL_ARM'];
  const prior=env.map(key=>process.env[key]);
  t.after(()=>{
    hook.deregister();
    env.forEach((key,i)=>{if(prior[i]===undefined) delete process.env[key]; else process.env[key]=prior[i];});
  });
  const {apply}=await import(entry);
  function run(arm,policy,monitorEnabled=false,extra={}) {
    process.env.DELTA_MONITOR_ARM=monitorEnabled?'monitor-on':'monitor-off';
    process.env.DELTA_TRIAL_ARM=arm;
    process.env.DELTA_REVIEW_POLICY=JSON.stringify(policy);
    return apply({}, {enabled:true,full:true,semanticPlannerEnabled:true,criticEnabled:true,monitorEnabled,...extra});
  }
  for(const [arm,policy] of Object.entries(independent)) {
    assert.equal(await run(arm,policy),true);
    assert.equal(await run('evolved',policy),true);
    await assert.rejects(run(arm,policy,true),/configuration/);
  }
  assert.equal(await run('monitor-on',fixed,true),true);
  await assert.rejects(run('check2',read2),/configuration/);
  await assert.rejects(run('evolved',{...read2,failedChecks:2}),/configuration/);
  await assert.rejects(run('evolved',read2,false,{deltaReviewPolicy:'other'}),/configuration/);
});

test('a v4 review is credited only when the corresponding planner request completes',()=>{
  const planner=new SemanticPlanner({semanticPlannerEnabled:true,explorationEnabled:true,
    semanticRouteWindow:12,reviewTimingPolicy:read2});
  const rows=Array.from('ABAB',(key,i)=>({id:'E'+i,key,tool:'read',stdout:key,stderr:'',
    before:'sha256:one',after:'sha256:one',executed:true,complete:true,executionStatus:'native_tool_returned'}));
  const route={id:'D1',executions:4,reviewed_at:0,progress_signal:'Locate the producer'};
  planner.state.timing={receipts:rows.map(r=>r.id)};
  planner.evaluateReviewTiming(route,Object.fromEntries(rows.map(r=>[r.id,r])),4);
  planner.started(4);
  const events=planner.drain();
  const pin={policy:read2,policyId:planner.reviewPolicyId};
  assert.deepEqual(timingExposure(events,pin).executedReasons,[]);
  events.push({event:'request_completed',role:'semantic_planner',completed:true});
  const exposure=timingExposure(events,pin);
  assert.equal(exposure.differentFromFixed,1);
  assert.deepEqual(exposure.executedReasons,['repeated_route_reads']);
  events.find(e=>e.event==='semantic_planner_started').trigger.evidence_ids=['unrelated'];
  assert.throws(()=>timingExposure(events,pin),/triggering observation/);
  events.find(e=>e.event==='delta_review_timing').reason='repeated_failed_check';
  assert.throws(()=>timingExposure(events,pin),/unregistered/);
});
