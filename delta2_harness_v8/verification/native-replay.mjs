// Evaluation-only replay. Stop per trace at the first changed action.
import {readFileSync} from 'node:fs';
import assert from 'node:assert/strict';
import {bootstrap} from '../evolution/cycle.mjs';
import {fitWindows,labelWindow,developmentWindows} from '../evolution/window-fit.mjs';
import {summarizeWindow} from '../src/window-signals.mjs';
import {featuresFor,decide,seedPolicy} from '../src/evolved-policy.mjs';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration} from '../src/policy.mjs';
import {applyEvolution} from '../src/harness-step.mjs';
const record=name=>JSON.parse(readFileSync(new URL('../../experiment_records/tb2-delta2-harness-v8-20261214/'+name+'.json',import.meta.url),'utf8').trim());
const {diagnostic,proposal}=bootstrap();
const training=developmentWindows(diagnostic);
const test=record('windows').filter(t=>t.split!=='fit');
assert.ok(test.every(t=>!diagnostic.includes(t.task)));
const tasks=[...new Set(training.map(t=>t.task))];
function trace(t,policy) {
  for(const [i,w] of t.windows.entries()) {
    const features={...featuresFor({actions:w.x.length,window:12,alternatives:w.a,
      signal:{action:'review',recentImprovement:w.progress}}),...summarizeWindow(w.x)};
    const {action}=decide(policy,features);
    if(action!=='review')return {task:t.task,arm:t.arm,window:i+1,action,subsequentStall:labelWindow(w)};
  }
  return null;
}
const folds=tasks.map(task=>{
  const p=fitWindows(seedPolicy(),training.filter(t=>t.task!==task)).policy;
  return {task,rules:p.rules,first:training.filter(t=>t.task===task).map(t=>trace(t,p)).filter(Boolean)};
});
const checks=test.map(t=>trace(t,proposal.policy)).filter(Boolean);
const unknown=[];
for(const {task,steps} of record('unknown-history')) {
  let pl,sig,clock=0,scope,receipts={};
  for(const event of steps) {
    if(event.plan) {
      pl=new SemanticPlanner(configuration({semanticPlannerEnabled:true,monitorEnabled:false,reviewTimingPolicy:proposal.policy}));
      pl.state.routes=[{id:event.plan,executions:0,status:'active',reviewed_at:0},...event.ready.map(id=>({id,status:'ready'}))];
      Object.assign(pl.state,{phase:'solving',active:event.plan,revision:event.revision,lastAttemptClock:clock,timing:{receipts:[]}});
      sig=null;
    } else if(event.timing) {
      sig=event.timing;
      clock=sig.clock;
    } else if(event.native && pl && event.native.id) {
      receipts[event.native.id]=event.native;
      pl.state.timing.receipts.push(event.native.id);
      scope=event.native.after;
    } else if(event.page && pl && sig) {
      pl.observeHistory(event.page);
      if(sig.unresolvedAction || sig.improvement || sig.public || sig.action==='review')continue;
      pl.active().executions=sig.actionsSinceReview;
      applyEvolution(pl,{clock,scope,tools:event.page.tools,evidence:receipts});
      if(pl.state.pending?.evolution) {
        unknown.push({task,request:event.page.request,scope,action:pl.state.pending.evolution.action});
        break;
      }
    }
  }
}
assert.ok(unknown.some(r=>r.task==='gpt2-codegolf' && r.request===42));
console.log(JSON.stringify({policy:proposal.policy,folds,checks,unknown,
  trainingTraces:training.length,trainingWindows:training.reduce((s,t)=>s+t.windows.length,0),
  externalTraces:test.length,externalWindows:test.reduce((s,t)=>s+t.windows.length,0),
  note:'Regular window feature replay, only the first changed choice per trace. The separate incomplete workspace check reconstructs archive timing with original receipt metadata. No simulation of model outputs.'},null,2));
