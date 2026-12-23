// Reuse the original replay drivers. Only the target module paths change.
// No archived commands or model responses are executed.
import assert from 'node:assert/strict';
import {readFileSync,readdirSync} from 'node:fs';
import {registerHooks} from 'node:module';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {policy,policyId} from '../../delta2_v2_v8p/src/fixed-profile.mjs';
import {workflowSourceIdentity} from '../../delta2_v2_v8p/src/workflow-runtime.mjs';
import {workflowSourceIdentity as parent} from '../../delta2_harness_v8p/src/workflow-runtime.mjs';
import * as base from '../../delta2_harness_v8p/src/evolved-policy.mjs';
import * as fixed from '../../delta2_v2_v8p/src/evolved-policy.mjs';
import {summarizeWindow} from '../../delta2_v2_v8p/src/window-signals.mjs';
import {opportunities} from '../../delta2_harness_v8p/verification/replay.mjs';

const url=p=>new URL(p,import.meta.url);
const read=p=>JSON.parse(readFileSync(url(p),'utf8'));
const sha=p=>createHash('sha256').update(readFileSync(url(p))).digest('hex');
const plan=read('../desktop-delta2-20261214/v8p-plan.json');
assert.equal(parent().sourceHash,plan.sourceHash);
assert.deepEqual(policy,plan.policies.incumbent);
const old='../../delta2_harness_v8p/src/', current='../../delta2_v2_v8p/src/';
const changed=readdirSync(url(old)).filter(n=>sha(old+n)!==sha(current+n));
assert.deepEqual(changed,['full-integration.mjs','plugin.mjs','policy.mjs','semantic-planner.mjs']);
const replay=url('../../delta2_harness_v8p/verification/replay.mjs?fixed');
const hooks=registerHooks({resolve(spec,context,next){
  if(context.parentURL===replay.href && spec.startsWith('../src/'))
    return next(url(current+spec.slice(7)).href,context);
  return next(spec,context);
}});
const {opportunities:fixedOpportunities}=await import(replay.href);
hooks.deregister();
const history='../tb2-delta2-history-v5-20261213/checked-history.json';
const windows='../tb2-delta2-harness-v8-20261214/windows.json';
const archive=read(history), panels=read(windows);
const results={};
function compare(type,features) {
  const expected=base.decide(plan.policies.incumbent,features);
  const actual=fixed.decide(policy,features);
  assert.deepEqual(actual,expected);
  assert.equal(actual.ruleIndex,-1);
  const row=results[type]??={matched:0,candidateWouldDiffer:0};
  row.matched++;
  if(base.decide(plan.policies.challenger,features).action!==actual.action)row.candidateWouldDiffer++;
}
for(const {steps} of archive) {
  const previous=[...opportunities(steps,plan.policies.incumbent)];
  const now=[...fixedOpportunities(steps,policy)];
  assert.deepEqual(now,previous);
  for(const p of now)compare('history',p.features);
}
for(const t of panels)for(const w of t.windows){
  const args={actions:w.x.length,window:12,alternatives:w.a,signal:{action:'review',recentImprovement:w.progress}};
  const f=fixed.featuresFor(args);
  assert.deepEqual(f,base.featuresFor(args));
  compare('scheduled',{...f,...summarizeWindow(w.x)});
}
assert.deepEqual([results.history.matched,results.scheduled.matched],[501,156]);
for(const row of Object.values(results))assert.ok(row.candidateWouldDiffer>0);
const driver=url('../tb2-delta2-v8p-expanded-20261214/replay/replay.mjs');
const script=readFileSync(driver,'utf8').replaceAll('delta2_harness_v8p','delta2_v2_v8p')
  .replace('const full=new FullTask(input)', "if(v==='delta2_v2_v8p')input.reviewTimingPolicy="+JSON.stringify(policy)+'; const full=new FullTask(input)');
assert.ok(script.includes('input.reviewTimingPolicy='));
const child=spawnSync(process.execPath,['--input-type=module'],{cwd:new URL('.',driver),input:script,encoding:'utf8'});
if(child.error)throw child.error;
assert.equal(child.status,0,child.stderr);
const fast=JSON.parse(child.stdout);
assert.equal(fast.sources.delta2_v2_v8p.sourceHash,workflowSourceIdentity().sourceHash);
assert.ok(fast.ok && fast.callback.length===9 && fast.controls.length===8);
console.log(JSON.stringify({parent:parent().sourceHash,source:workflowSourceIdentity().sourceHash,policyId,
  historyArchive:sha(history),windowArchive:sha(windows),historyTraces:archive.length,windowTraces:panels.length,
  ...results,fastText:{input:fast.input,callbacks:fast.callback.length,
    fixedCallbacks:fast.callback.filter(c=>c.v==='delta2_v2_v8p').length,controls:fast.controls.length},
  llmCalls:0,toolCalls:0},null,2));
