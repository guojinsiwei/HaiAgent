// V2 generation uses exact development cuts, never same-step correlations.
import fs from 'node:fs';
import path from 'node:path';
import {canonical,hash,read,sourceLock} from './evolution.mjs';
import {SUZController} from './yz_source/src/controller.mjs';
import {validateEvolutionPolicy,policyHash,evaluateEligibility} from './yz_source/src/evolution-policy.mjs';

export const observedPolicy = benchmark => validateEvolutionPolicy({schema_version:2,
  kind:'defer_observed_progress_review',max_deferrals:1,scope:{benchmarks:[benchmark]}});

export function diagnoseFrozenCuts(manifestPath,runtimeRoot) {
  const runtimeHash=sourceLock(runtimeRoot).sha256,manifest=read(manifestPath),rows=[];
  if(manifest.kind!=='frozen_schedule_cuts')throw Error('frozen schedule manifest required');
  const taskSplits=new Map();
  for(const entry of manifest.rows){
    if(!['development','holdout'].includes(entry.split)||!['normal','problem'].includes(entry.label))throw Error('invalid cut split/label');
    const raw=fs.readFileSync(path.resolve(path.dirname(manifestPath),entry.path));
    if(hash(raw)!==entry.sha256)throw Error('frozen input drift');
    const cut=JSON.parse(raw),state=structuredClone(cut.state);
    if(cut.schema_version!==1||cut.kind!=='schedule_cut'||typeof cut.synthetic!=='boolean'||cut.synthetic!==entry.synthetic||
       cut.config.taskId!==state.taskId||cut.config.instruction!==state.instruction||state.taskId!==entry.task_id)throw Error('cut identity mismatch');
    if(taskSplits.has(state.taskId)&&taskSplits.get(state.taskId)!==entry.split)throw Error('task leaks across splits');
    taskSplits.set(state.taskId,entry.split);
    if(!cut.synthetic){
      if(cut.runtime_source_sha256!==runtimeHash)throw Error('cut runtime source mismatch');
      if(canonical((state.frames??[]).map(f=>f.sha256).sort())!==canonical((entry.frames??[]).map(f=>f.sha256).sort()))throw Error('frame coverage mismatch');
      for(const f of entry.frames??[])if(hash(fs.readFileSync(path.resolve(path.dirname(manifestPath),f.path)))!==f.sha256)throw Error('frozen frame drift');
    }
    const policy=observedPolicy(cut.config.benchmark),saved=state.harnessEvolution;
    // For diagnosis only, inspect native baseline independently from overlay counters.
    // Keep the saved counter separately: a consumed frame cannot be proposed again.
    delete state.harnessEvolution;
    const c=new SUZController({...cut.config,state,evolutionPolicy:null});
    const baseline=c.schedule();
    if(!cut.baseline_schedule||canonical(baseline)!==canonical(cut.baseline_schedule))throw Error('captured baseline schedule mismatch');
    const assessment=evaluateEligibility(c,baseline,cut.config.benchmark,policy);
    const eligible=assessment.eligible&&!saved?.must_plan;
    rows.push({task_id:state.taskId,benchmark:cut.config.benchmark,source_sha256:entry.sha256,
      split:entry.split,label:entry.label,synthetic:cut.synthetic,eligible,
      reason:saved?.must_plan?'existing_deferral_budget_consumed':assessment.reason,
      execution_receipt_status:state.evidence[state.recent.at(-1)]?.receipt_status??null,
      baseline_schedule:baseline,assessment});
  }
  return {kind:'exact_schedule_diagnosis',schema_version:2,runtime_sha256:runtimeHash,
    manifest_sha256:hash(fs.readFileSync(manifestPath)),rows};
}

export function proposeObserved(diagnosis,runtimeHash,{allowSynthetic=false}={}) {
  if(!/^[a-f0-9]{64}$/.test(runtimeHash))throw Error('runtime source hash required');
  if(diagnosis.kind!=='exact_schedule_diagnosis')return [];
  if(diagnosis.runtime_sha256!==runtimeHash)throw Error('diagnosis source mismatch');
  const eligible=diagnosis.rows.filter(r=>r.split==='development'&&r.eligible===true&&
    (r.synthetic===false||allowSynthetic&&r.synthetic===true));
  return [...new Set(eligible.map(r=>r.benchmark))].sort().map(benchmark=>{
    const support=eligible.filter(r=>r.benchmark===benchmark),policy=observedPolicy(benchmark);
    const synthetic=support.some(r=>r.synthetic),body={schema_version:2,policy,policy_hash:policyHash(policy),
      base_source_sha256:runtimeHash,diagnosis_sha256:hash(diagnosis),
      support:support.map(r=>({task_id:r.task_id,sha256:r.source_sha256})),
      hypothesis:'Defer one periodic Planner review only after current accepted Monitor progress on a changed observed image; preserve unknown execution status.',
      generated_by:'exact_cut_bounded_grammar_v2',status:synthetic?'mechanism_only':'proposed',synthetic,
      coverage:synthetic?'synthetic_mechanism_only':'real_cut_activation_observed'};
    return {...body,id:'schedule-'+hash(body).slice(0,16)};
  });
}
