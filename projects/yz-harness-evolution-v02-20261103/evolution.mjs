// Bounded, evidence-driven strategy search. No model calls, GUI actions, or deployment.
import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import {SUZController} from './yz_source/src/controller.mjs';
import {validateEvolutionPolicy, policyHash} from './yz_source/src/evolution-policy.mjs';
export {sourceLock} from './yz_source/src/source-lock.mjs';
import {sourceLock} from './yz_source/src/source-lock.mjs';

export const canonical = x => JSON.stringify(x, (_, v) => v && typeof v === 'object' && !Array.isArray(v)
  ? Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]])) : v);
export const hash = x => crypto.createHash('sha256').update(typeof x === 'string' || Buffer.isBuffer(x) ? x : canonical(x)).digest('hex');
export const read = p => JSON.parse(fs.readFileSync(p, 'utf8').replace(/^\uFEFF/, ''));
export function write(p, value) {
  fs.mkdirSync(path.dirname(p), {recursive:true});
  const tmp = p + '.' + crypto.randomUUID() + '.tmp';
  fs.writeFileSync(tmp, JSON.stringify(value, null, 2) + '\n'); fs.renameSync(tmp, p);
}
export function files(root, name) {
  const out=[];
  for (const entry of fs.readdirSync(root,{withFileTypes:true})) {
    if (entry.isSymbolicLink()) continue;
    const p=path.join(root,entry.name);
    if(entry.isDirectory()) out.push(...files(p,name)); else if(entry.name===name) out.push(p);
  }
  return out.sort();
}
const benchmarkFor = p => p.split(/[\\/]/).find(x=>['osworld','osworld_v2','androidworld','visualwebarena','webarena_verified','windowsagentarena'].includes(x)) ?? 'unknown';

export function diagnose(root) {
  const attempts=[];
  for(const p of files(root,'controller.json')) {
    const raw=fs.readFileSync(p), s=JSON.parse(raw.toString('utf8').replace(/^\uFEFF/,''));
    const events=s.events??[], evidence=Object.values(s.evidence??{});
    const windows=events.filter(e=>e.type==='semantic_replan_queued'&&e.trigger?.kind==='route_window');
    const paired=windows.filter(e=>(s.feedback??[]).some(f=>f.role==='monitor'&&f.step===e.step&&f.verdict==='progress'&&f.latest_action?.outcome==='effective'));
    attempts.push({source:path.resolve(p),source_sha256:hash(raw),task_id:s.taskId,benchmark:benchmarkFor(p),
      periodic_reviews:windows.length,same_step_progress:paired.length,
      explicit_success_receipts:evidence.filter(e=>e.receipt_status==='success').length,
      unknown_receipts:evidence.filter(e=>e.receipt_status!=='success'&&e.receipt_status!=='failure').length,
      protocol_errors:(s.roleErrors??[]).length,already_continued:events.filter(e=>e.type==='productive_route_continued').length,
      snapshot_kind:'final_state_only',exact_schedule_replay_available:false});
  }
  return {schema_version:1,kind:'historical_diagnosis',attempts,source_digest:hash(attempts),
    limitations:['Final snapshots cannot reconstruct pre-call controller state.',
      'Periodic review plus progress is a hypothesis signal; it does not prove a redundant call.',
      'Unknown execution receipts cannot be upgraded to success.'],
    totals:{attempts:attempts.length,periodic_reviews:attempts.reduce((n,a)=>n+a.periodic_reviews,0),
      same_step_progress:attempts.reduce((n,a)=>n+a.same_step_progress,0),
      explicit_success_receipts:attempts.reduce((n,a)=>n+a.explicit_success_receipts,0)}};
}

// Finite grammar search: choose benchmark scopes from recurring observed issues.
// LLM proposal generation is deliberately not required or claimed in v0.1.
export function propose(diagnosis, baseSourceHash) {
  if(!/^[a-f0-9]{64}$/.test(baseSourceHash)) throw Error('base source hash required');
  const benchmarks=[...new Set(diagnosis.attempts.filter(a=>a.periodic_reviews>0&&a.same_step_progress>0&&a.benchmark!=='unknown').map(a=>a.benchmark))].sort();
  return benchmarks.map(benchmark=>{
    const support=diagnosis.attempts.filter(a=>a.benchmark===benchmark&&a.periodic_reviews>0&&a.same_step_progress>0);
    const policy=validateEvolutionPolicy({schema_version:1,kind:'defer_productive_route_review',max_deferrals:1,scope:{benchmarks:[benchmark]}});
    const body={schema_version:1,policy,policy_hash:policyHash(policy),base_source_sha256:baseSourceHash,
      diagnosis_sha256:hash(diagnosis),support:support.map(a=>({task_id:a.task_id,sha256:a.source_sha256})),
      hypothesis:'A current validated progress review may allow one periodic Planner deferral; anomaly and acceptance checks remain mandatory.',
      generated_by:'bounded_trace_grammar_v1',status:'proposed',
      coverage:support.some(a=>a.explicit_success_receipts>0)?'exact_cut_required':'success_receipt_coverage_missing'};
    return {...body,id:'schedule-'+hash(body).slice(0,16)};
  });
}

export function verifyCandidate(candidate, runtimeRoot) {
  if(policyHash(validateEvolutionPolicy(candidate.policy))!==candidate.policy_hash) throw Error('policy hash mismatch');
  if(sourceLock(runtimeRoot).sha256!==candidate.base_source_sha256) throw Error('runtime source drift');
  const {id,...body}=candidate;
  if(id!=='schedule-'+hash(body).slice(0,16)) throw Error('candidate content drift');
}

// Freeze copied inputs, never turn terminal states into pretend pre-call states.
export function freezeCuts(inputs, destination) {
  if(fs.existsSync(destination)) throw Error('freeze destination exists');
  const rows=inputs.map((item,i)=>{
    if(!['normal','problem'].includes(item.label)||!['development','holdout'].includes(item.split)) throw Error('explicit label and split required');
    const raw=fs.readFileSync(item.path),cut=JSON.parse(raw.toString('utf8'));
    if(cut.kind!=='schedule_cut'||cut.schema_version!==1||!cut.state||!cut.config||typeof cut.synthetic!=='boolean') throw Error('exact schedule cut required');
    if(!cut.synthetic&&(!cut.baseline_schedule||!/^[a-f0-9]{64}$/.test(cut.runtime_source_sha256??'')))throw Error('real cut baseline and runtime source binding required');
    if(cut.config.taskId!==cut.state.taskId||cut.config.instruction!==cut.state.instruction) throw Error('cut identity mismatch');
    const frames=[];
    if(!cut.synthetic)for(const f of cut.state.frames??[]){
      if(!/^(F\d+|T\d+_\d+)$/.test(f.id))throw Error('invalid archived frame ID');
      const filename=path.resolve(path.dirname(item.path),cut.frame_directory??'../frames',`${f.id}.png`);
      const bytes=fs.readFileSync(filename);
      if(hash(bytes)!==f.sha256)throw Error('frame archive hash mismatch');
      frames.push({path:`frames/${i}/${f.id}.png`,sha256:f.sha256,bytes});
    }
    return {...item,path:`inputs/${i}.json`,source:path.resolve(item.path),sha256:hash(raw),task_id:cut.state.taskId,
      synthetic:cut.synthetic,frames,raw};
  });
  if(new Set(rows.map(x=>x.sha256)).size!==rows.length) throw Error('duplicate frozen inputs');
  const splitByTask=new Map();
  for(const r of rows){if(splitByTask.has(r.task_id)&&splitByTask.get(r.task_id)!==r.split)throw Error('task leaks across splits');splitByTask.set(r.task_id,r.split);}
  fs.mkdirSync(path.join(destination,'inputs'),{recursive:true});
  for(const row of rows){
    fs.writeFileSync(path.join(destination,row.path),row.raw);
    for(const f of row.frames){fs.mkdirSync(path.dirname(path.join(destination,f.path)),{recursive:true});fs.writeFileSync(path.join(destination,f.path),f.bytes);}
  }
  const manifest={schema_version:1,kind:'frozen_schedule_cuts',rows:rows.map(({raw,frames,...r})=>({...r,frames:frames.map(({bytes,...f})=>f)}))};
  write(path.join(destination,'manifest.json'),manifest);return manifest;
}

export function replay(manifestPath,candidate,runtimeRoot) {
  verifyCandidate(candidate,runtimeRoot);
  const manifest=read(manifestPath),rows=[];
  for(const row of manifest.rows){
    const raw=fs.readFileSync(path.resolve(path.dirname(manifestPath),row.path));
    if(hash(raw)!==row.sha256)throw Error('frozen input drift');
    const cut=JSON.parse(raw),baseState=structuredClone(cut.state),candidateState=structuredClone(cut.state);
    if(!cut.synthetic&&cut.runtime_source_sha256!==candidate.base_source_sha256)throw Error('cut runtime source mismatch');
    if(cut.synthetic!==row.synthetic||cut.state.taskId!==row.task_id)throw Error('manifest identity mismatch');
    if(!cut.synthetic){
      const expected=(cut.state.frames??[]).map(f=>f.sha256).sort();
      const actual=(row.frames??[]).map(f=>f.sha256).sort();
      if(canonical(expected)!==canonical(actual))throw Error('frozen frame coverage mismatch');
    }
    for(const f of row.frames??[])if(hash(fs.readFileSync(path.resolve(path.dirname(manifestPath),f.path)))!==f.sha256)throw Error('frozen frame drift');
    // Explicit counterfactual binding: all task/goal/evidence state is preserved.
    delete baseState.harnessEvolution;
    if(candidateState.harnessEvolution){
      if(candidateState.harnessEvolution.policy_hash!==candidate.policy_hash)throw Error('cut belongs to another policy');
      candidateState.harnessEvolution.mode='enforce';
    }
    const baseConfig={...cut.config,state:baseState,evolutionPolicy:null};
    const candConfig={...cut.config,state:candidateState,evolutionPolicy:candidate.policy,evolutionMode:'enforce'};
    const base=new SUZController(baseConfig), cand=new SUZController(candConfig);
    const baseline=base.schedule(),actual=cand.schedule();
    if(cut.baseline_schedule&&canonical(baseline)!==canonical(cut.baseline_schedule))throw Error('captured baseline schedule mismatch');
    const fields=new Set([...Object.keys(baseline),...Object.keys(actual)]);
    const changed=[...fields].filter(k=>canonical(baseline[k])!==canonical(actual[k]));
    const valid=changed.every(k=>k==='plan')&&(!changed.length||baseline.plan===true&&actual.plan===false);
    rows.push({task_id:row.task_id,label:row.label,split:row.split,synthetic:row.synthetic,input_sha256:row.sha256,
      baseline,actual,invariant_pass:valid,changed:changed.length>0,
      status:!valid?'regression':changed.length?'needs_interaction':'schedule_unchanged',
      counterfactual_transform:'baseline removes policy state; candidate rebinds shadow mode to enforce, retaining deferral counters',
      decision:cand.state.events.filter(e=>e.type==='evolution_schedule_decision').at(-1)??null});
  }
  return {schema_version:1,kind:'offline_schedule_replay',candidate_id:candidate.id,policy_hash:candidate.policy_hash,
    candidate_sha256:hash(candidate),manifest_sha256:hash(fs.readFileSync(manifestPath)),base_source_sha256:candidate.base_source_sha256,
    rows,passed:rows.length>0&&rows.every(r=>r.invariant_pass),model_calls:0,gui_actions:0,
    real_model_validated:false,full_episode_validated:false,promotable:false};
}

// Verification receipts must reference the actual artifacts. This is an evidence
// intake contract, not an oracle that can infer semantic truth from JSON.
export function promotionDecision(candidate,offline,validation,receiptRoot) {
  const reasons=[];
  if(candidate.synthetic===true)reasons.push('synthetic_candidate_not_promotable');
  if(offline.candidate_sha256!==hash(candidate)||offline.policy_hash!==candidate.policy_hash||!offline.passed)reasons.push('offline_candidate_mismatch_or_failure');
  const holdout=offline.rows?.filter(r=>r.split==='holdout'&&!r.synthetic)??[];
  if(!['normal','problem'].every(label=>holdout.some(r=>r.label===label)))reasons.push('real_normal_and_problem_holdouts_required');
  if(holdout.some(r=>!r.invariant_pass))reasons.push('offline_regression');
  if(!holdout.some(r=>r.changed===true))reasons.push('no_real_policy_activation');
  if(validation?.candidate_sha256!==hash(candidate)||validation?.manifest_sha256!==offline.manifest_sha256)reasons.push('validation_binding_missing');
  const support=new Set(candidate.support.map(s=>s.task_id));
  if(holdout.some(r=>support.has(r.task_id)))reasons.push('development_task_in_holdout');
  const pairs=validation?.pairs??[];
  if(!pairs.length)reasons.push('real_paired_validation_required');
  let improved=false; const seen=new Set();
  for(const pair of pairs){
    if(seen.has(pair.task_id))reasons.push('duplicate_task');seen.add(pair.task_id);
    if(support.has(pair.task_id)||pair.split!=='holdout')reasons.push('episode_holdout_required');
    if(pair.synthetic!==false||pair.model_config_equal!==true||pair.initial_state_equal!==true)reasons.push('matched_real_inputs_required');
    for(const arm of ['baseline','candidate']){
      const run=pair[arm];
      if(!run||run.ledger_closed!==true||!Number.isFinite(run.total_cost)||run.total_cost<0||!Number.isFinite(run.official_score)||run.official_score<0||run.official_score>1) {reasons.push('invalid_or_unsettled_run');continue;}
      if(run.production_gate_pass!==true||run.engineering_failure!==false)reasons.push('production_gate_or_engineering_failure');
      if(!Number.isInteger(run.model_calls)||run.model_calls<1)reasons.push('real_calls_required');
      if(!['raw_responses','ledger','production_gate','official_result','run_config','initial_state'].every(k=>run.artifacts?.[k]))reasons.push('missing_artifacts');
      for(const a of Object.values(run.artifacts??{})){
        const p=path.resolve(receiptRoot,a.path??'');
        if(!fs.existsSync(p)||!fs.statSync(p).isFile()||hash(fs.readFileSync(p))!==a.sha256)reasons.push('artifact_hash_mismatch');
      }
      try {
        const artifact=k=>path.resolve(receiptRoot,run.artifacts[k].path);
        const jsonl=k=>fs.readFileSync(artifact(k),'utf8').trim().split(/\r?\n/).filter(Boolean).map(s=>JSON.parse(s));
        const ledger=jsonl('ledger'),latest=new Map();
        for(const row of ledger){if(row.id===undefined)throw Error('ledger ID missing');latest.set(row.id,row);}
        if(!latest.size||[...latest.values()].some(r=>!['settled','not_sent'].includes(r.status)||!Number.isFinite(r.charge_cny)||r.charge_cny<0))reasons.push('ledger_not_closed');
        const settled=[...latest.values()].filter(r=>r.status==='settled');
        const total=[...latest.values()].reduce((n,r)=>n+r.charge_cny,0);
        const responses=jsonl('raw_responses'),responseIds=new Set(responses.filter(r=>Array.isArray(r.choices)&&r.choices.length).map(r=>r.id));
        if(settled.length!==run.model_calls||settled.some(r=>!responseIds.has(r.id))||Math.abs(total-run.total_cost)>1e-8)reasons.push('ledger_or_response_summary_mismatch');
        const official=read(artifact('official_result')),gate=read(artifact('production_gate'));
        if(official.official_score!==run.official_score||official.task_id!==pair.task_id||official.outcome_kind!=='agent_completed')reasons.push('official_result_mismatch');
        if(gate.allowed!==true||gate.task_id!==pair.task_id||gate.policy_hash!==(arm==='candidate'?candidate.policy_hash:null))reasons.push('actual_production_gate_failed');
        const cfg=read(artifact('run_config'));
        if(!cfg.solver_model||!cfg.role_model||!Number.isFinite(cfg.max_output_tokens)||!Object.hasOwn(cfg,'reasoning_effort'))reasons.push('model_settings_incomplete');
        if(arm==='candidate'&&(policyHash(cfg.evolution_policy)!==candidate.policy_hash||cfg.evolution_mode!=='enforce'||cfg.evolution_source_sha256!==candidate.base_source_sha256))reasons.push('run_policy_mismatch');
        if(arm==='baseline'&&cfg.evolution_policy)reasons.push('baseline_has_intervention');
      } catch { reasons.push('unreadable_validation_artifacts'); }
    }
    if(pair.baseline&&pair.candidate){
      if(pair.candidate.official_score<pair.baseline.official_score)reasons.push('official_score_regression');
      if(pair.candidate.total_cost>pair.baseline.total_cost)reasons.push('cost_regression');
      if(pair.candidate.official_score>pair.baseline.official_score||pair.candidate.total_cost<pair.baseline.total_cost)improved=true;
      try {
        const invariantConfig=arm=>{
          const cfg=read(path.resolve(receiptRoot,pair[arm].artifacts.run_config.path));
          for(const k of ['evolution_policy','evolution_mode','capture_evolution_cuts','evolution_source_sha256'])delete cfg[k];
          return cfg;
        };
        if(canonical(invariantConfig('baseline'))!==canonical(invariantConfig('candidate')))reasons.push('input_hash_mismatch');
      }catch{reasons.push('input_hash_mismatch');}
      if(pair.baseline.artifacts?.initial_state?.sha256!==pair.candidate.artifacts?.initial_state?.sha256)reasons.push('input_hash_mismatch');
    }
  }
  if(!['normal','problem'].every(label=>pairs.some(p=>p.label===label)))reasons.push('paired_normal_and_problem_required');
  if(!improved)reasons.push('no_measured_benefit');
  return {accepted:reasons.length===0,reasons:[...new Set(reasons)],candidate_id:candidate.id};
}

export function registryUpdate(registryPath,candidate,action,evidence={}) {
  const r=fs.existsSync(registryPath)?read(registryPath):{schema_version:1,active:null,shadow:null,history:[]};
  if(action==='shadow')r.shadow={candidate_id:candidate.id,policy:candidate.policy,policy_hash:candidate.policy_hash};
  else if(action==='promote'){
    if(evidence.accepted!==true||evidence.candidate_id!==candidate.id)throw Error('promotion evidence rejected');
    r.history.push({action:'promote',previous:r.active,next:candidate.id,evidence});
    r.active={candidate_id:candidate.id,policy:candidate.policy,policy_hash:candidate.policy_hash};
  } else if(action==='rollback'){
    if(!evidence.reason)throw Error('rollback reason required');
    r.history.push({action:'rollback',previous:r.active,reason:evidence.reason});r.active=null;
  } else throw Error('unknown registry action');
  write(registryPath,r);return r;
}
