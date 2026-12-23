// Masked, historical v2 evaluations. No shell commands, answers, scores or
// future observations are supplied to the router. Reconstruct only the
// categorical choice set and its numeric evaluations, not the original text.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
import {SemanticPlanner} from '../src/semantic-planner.mjs';
import {configuration} from '../src/policy.mjs';
import {routeReviewPolicy} from '../src/review-timing.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {seed,parsePolicy,planStep,repeatedPrefix} from '../src/exploration-policy.mjs';
import {seedWorkflow} from '../src/workflow.mjs';
import {SemanticPlanner as Original} from '../../experiment_records/desktop-delta2-20261214/project/src/semantic-planner.mjs';
import {workflowSourceIdentity as originalIdentity} from '../../experiment_records/desktop-delta2-20261214/project/src/workflow-runtime.mjs';

const url=s=>new URL(s,import.meta.url);
const sha=path=>createHash('sha256').update(readFileSync(url(path))).digest('hex');
const audit=JSON.parse(readFileSync(url('monitor-off.json')));
const dir='../../experiment_records/desktop-delta2-20261214/project/src/';
assert.equal(audit.source,originalIdentity().sourceHash);
assert.equal(audit.source,'c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf');
const edited=readdirSync(url(dir)).filter(name=>sha(dir+name)!==sha('../src/'+name)).sort();
assert.deepEqual(edited,['appworld-review.mjs','full-integration.mjs','plugin.mjs','public-contract.mjs',
  'review-policy.mjs','review-workspace.mjs','roles.mjs','semantic-planner.mjs','workflow-runtime.mjs','workflow.mjs','workspace.mjs']);
const config=configuration({semanticPlannerEnabled:true,monitorEnabled:false,semanticReconnaissanceSteps:3,
  reviewTimingPolicy:routeReviewPolicy,explorationPolicy:seed});
process.env.HLD_PLANNER_PROTOCOL='3';
let matched=0,starts=0,firstExposure=0,switches=0;
const exposure={};
for(const trace of audit.traces) {
  const a=new Original(config), b=new SemanticPlanner(config);
  let first=false;
  for(const e of trace.events) {
    if(e.type==='start') {
      starts++;
      for(const p of [a,b]) { p.queue(e.kind); p.started(starts); }
      const args=[{trigger:b.state.pending},seedWorkflow(),'v2 prompt'];
      const fixed=planStep(b,...args);
      assert.equal(fixed.plannerPrompt,args[2]);
      assert.equal(fixed.snapshot.id,args[1].id);
      // Predefined sensitivity run. Count only first divergence per trace.
      if (!first) {
        const p=new SemanticPlanner({...config,explorationPolicy:parsePolicy({version:1,rules:{
          initial:'propose',alternatives:'revisit',single:'branch',blocked:'compare'}})},structuredClone(b.state));
        const {state,action}=planStep(p,...args).decision;
        if(action!=='native') {firstExposure++;first=true;exposure[state]=(exposure[state]??0)+1;}
      }
    }
    if(e.type!=='select') continue;
    const evaluation=x=>({suitability:x.score,disposition:x.disposition,reason:'masked',evidence_ids:[]});
    const answer={task_model:{problem:'masked',environment:'masked',unknowns:[]},reason:'masked',evidence_ids:[],
      contrast:{dimension:'hypothesis',reason:'masked'},
      new_routes:e.proposals.map(id=>({hypothesis:'premise '+id,mechanism:'method '+id,target:'target '+id,
        steps:['observe','check'],progress_signal:'progress',abandon_when:'refutation',evidence_ids:[],
        evaluation:evaluation(e.evaluations.find(x=>x.route===id))})),
      existing_evaluations:Object.fromEntries(e.evaluations.filter(x=>x.current&&!e.proposals.includes(x.route))
        .map(x=>[x.route,evaluation(x)]))};
    assert.equal(a.state.active,e.prior);
    for(const p of [a,b]) p.accept(answer,{},starts,undefined,'3');
    assert.equal(a.state.active,e.chosen);
    assert.deepEqual(b.state,a.state);
    matched++;
    if(e.prior && e.prior!==e.chosen)switches++;
  }
}
assert.equal(matched,32);
const driver=url('../../experiment_records/tb2-delta2-v8p-expanded-20261214/replay/replay.mjs');
const script=readFileSync(driver,'utf8').replaceAll('delta2_harness_v8p','delta2_evo');
const child=spawnSync(process.execPath,['--input-type=module'],{cwd:new URL('.',driver),input:script,encoding:'utf8'});
assert.equal(child.status,0,child.stderr);
const fast=JSON.parse(child.stdout);
assert.equal(fast.sources.delta2_evo.sourceHash,workflowSourceIdentity().sourceHash);
assert.ok(fast.ok && fast.callback.length===9 && fast.controls.length===8);
const windows='../../experiment_records/tb2-delta2-harness-v8-20261214/windows.json';
assert.equal(sha(windows),'d7d0d82aea7955091af3cd42e2bbc63ef55005b3f41ea2e15c4e8f001fabfb11');
const traces=JSON.parse(readFileSync(url(windows)));
const all=traces.flatMap(t=>t.windows);
// Prefixes are anonymized. Additional live checks can only reduce eligibility.
const repeats=traces.filter(t=>t.windows.some(w=>w.x.slice(3,11).some((_,i)=>repeatedPrefix(w.x.slice(0,i+4))))).length;
console.log(JSON.stringify({base:audit.source,source:workflowSourceIdentity().sourceHash,edited,
  originalV2:{journals:audit.traces.length,starts,matched,switches,firstExposure,exposure},
  background:{callbacks:fast.callback.filter(c=>c.v==='delta2_evo').length,controls:fast.controls.length},
  retrospective:{traces:traces.length,windows:all.length,retainedAlternatives:all.filter(w=>w.a).length,
    possibleEarlyReviewTraces:repeats},modelCalls:0,training:false},null,2));
