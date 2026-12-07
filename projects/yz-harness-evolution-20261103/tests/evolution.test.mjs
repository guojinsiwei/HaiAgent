import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {canonical, hash, read, write, diagnose, propose, sourceLock, verifyCandidate,
  freezeCuts, replay, promotionDecision, registryUpdate} from '../evolution.mjs';
import {SUZController} from '../yz_source/src/controller.mjs';

// All fixtures in this file are synthetic mechanism tests. They are never
// supplied as historical data or as real validation receipts for deployment.
function workspace(t) {
  const base=fileURLToPath(new URL('../.test-tmp/',import.meta.url));
  fs.mkdirSync(base,{recursive:true});
  const root=fs.mkdtempSync(path.join(base,'yz-evolution-test-'));
  t.after(()=>fs.rmSync(root,{recursive:true,force:true}));
  return root;
}
function diagnosticState(taskId='development-task') {
  return {taskId,events:[{type:'semantic_replan_queued',step:8,trigger:{kind:'route_window'}}],
    feedback:[{role:'monitor',step:8,verdict:'progress',latest_action:{outcome:'effective'}}],
    evidence:{E8:{receipt_status:'unknown'}},roleErrors:[]};
}
function candidateFixture(t) {
  const root=workspace(t), runtime=path.join(root,'runtime');
  write(path.join(runtime,'source.json'),{fixture:'synthetic runtime for lock tests'});
  write(path.join(root,'traces','osworld','development-task','controller.json'),diagnosticState());
  const diagnosis=diagnose(path.join(root,'traces'));
  return {root,runtime,diagnosis,candidate:propose(diagnosis,sourceLock(runtime).sha256)[0]};
}
function cut(taskId='cut-task',synthetic=true) {
  const config={taskId,instruction:'Synthetic mechanism task',benchmark:'osworld',adaptiveRecovery:true};
  const controller=new SUZController(config);
  return {schema_version:1,kind:'schedule_cut',synthetic,config,state:controller.snapshot(),baseline_schedule:controller.schedule()};
}
function cutFile(root,id,value=cut(id)) {
  const p=path.join(root,`${id}.json`);write(p,value);return p;
}
function receiptFixture(t) {
  const base=candidateFixture(t), {root,candidate}=base;
  const manifestHash=hash('synthetic frozen manifest');
  const offline={candidate_sha256:hash(candidate),policy_hash:candidate.policy_hash,passed:true,
    manifest_sha256:manifestHash,rows:[
      {task_id:'holdout-normal',label:'normal',split:'holdout',synthetic:false,invariant_pass:true},
      {task_id:'holdout-problem',label:'problem',split:'holdout',synthetic:false,invariant_pass:true}]};
  const artifact=(name,value)=>{
    const p=path.join(root,'artifacts',name+'.json');write(p,value);
    return {path:path.relative(root,p),sha256:hash(fs.readFileSync(p))};
  };
  const common={
    run_config:artifact('run-config',{fixture_only:true,model:'injected client'}),
    initial_state:artifact('initial-state',{fixture_only:true,screen:'test'}),
    raw_responses:artifact('responses',{fixture_only:true,response:'test'}),
    ledger:artifact('ledger',{fixture_only:true,closed:true}),
    production_gate:artifact('gate',{fixture_only:true,allowed:true}),
    official_result:artifact('score',{fixture_only:true,score:1})};
  const run=cost=>({ledger_closed:true,total_cost:cost,official_score:1,production_gate_pass:true,
    engineering_failure:false,model_calls:1,artifacts:structuredClone(common)});
  const validation={candidate_sha256:hash(candidate),manifest_sha256:manifestHash,
    pairs:['normal','problem'].map(label=>({task_id:`holdout-${label}`,label,split:'holdout',
      synthetic:false,model_config_equal:true,initial_state_equal:true,baseline:run(2),candidate:run(1)}))};
  return {...base,offline,validation};
}

test('diagnosis counts actual trace events, preserves uncertainty, and hashes sources',t=>{
  const root=workspace(t), p=path.join(root,'osworld','task','controller.json');
  const state=diagnosticState();state.evidence.E9={receipt_status:'failure'};
  state.events.push({type:'productive_route_continued'});state.roleErrors.push({role:'planner'});write(p,state);
  const result=diagnose(root);
  assert.deepEqual(result.totals,{attempts:1,periodic_reviews:1,same_step_progress:1,explicit_success_receipts:0});
  assert.equal(result.attempts[0].unknown_receipts,1);
  assert.equal(result.attempts[0].protocol_errors,1);
  assert.equal(result.attempts[0].already_continued,1);
  assert.equal(result.attempts[0].source_sha256,hash(fs.readFileSync(p)));
  assert.equal(result.attempts[0].exact_schedule_replay_available,false);
  assert.deepEqual(diagnose(root),result);
});

test('bounded proposer abstains without relevant evidence and scopes candidates deterministically',t=>{
  const {diagnosis,candidate}=candidateFixture(t), base=hash('test source');
  assert.deepEqual(propose({...diagnosis,attempts:[]},base),[]);
  const noProgress=structuredClone(diagnosis);noProgress.attempts[0].same_step_progress=0;
  assert.deepEqual(propose(noProgress,base),[]);
  const unknown=structuredClone(diagnosis);unknown.attempts[0].benchmark='unknown';
  assert.deepEqual(propose(unknown,base),[]);
  assert.deepEqual(candidate.policy.scope.benchmarks,['osworld']);
  assert.equal(candidate.coverage,'success_receipt_coverage_missing');
  assert.equal(candidate.generated_by,'bounded_trace_grammar_v1');
  assert.deepEqual(propose(diagnosis,base),propose(diagnosis,base));
  assert.throws(()=>propose(diagnosis,'bad'),/source hash/);
  assert.equal(hash({b:2,a:1}),hash({a:1,b:2}));
  assert.equal(canonical({b:2,a:1}),'\{"a":1,"b":2\}');
});

test('source and candidate locks reject changed runtime bytes or changed proposal metadata',t=>{
  const {candidate,runtime}=candidateFixture(t);
  assert.doesNotThrow(()=>verifyCandidate(candidate,runtime));
  const modified=structuredClone(candidate);modified.hypothesis='edited after freeze';
  assert.throws(()=>verifyCandidate(modified,runtime),/candidate content drift/);
  const badPolicy=structuredClone(candidate);badPolicy.policy.scope.benchmarks=['androidworld'];
  assert.throws(()=>verifyCandidate(badPolicy,runtime),/policy hash mismatch/);
  write(path.join(runtime,'source.json'),{fixture:'changed source'});
  assert.throws(()=>verifyCandidate(candidate,runtime),/runtime source drift/);
});

test('freeze refuses final snapshots, invalid provenance labels, and mismatched task identities',t=>{
  const root=workspace(t), p=cutFile(root,'final',diagnosticState());
  assert.throws(()=>freezeCuts([{path:p,label:'problem',split:'development'}],path.join(root,'frozen')),/exact schedule cut/);
  assert.equal(fs.existsSync(path.join(root,'frozen')),false);
  const c=cut();c.config.taskId='another';write(p,c);
  assert.throws(()=>freezeCuts([{path:p,label:'normal',split:'holdout'}],path.join(root,'frozen')),/identity mismatch/);
  assert.throws(()=>freezeCuts([{path:p,label:'positive',split:'holdout'}],path.join(root,'frozen')),/label and split/);
});

test('freeze detects duplicate inputs and task leakage before copying any artifact',t=>{
  const root=workspace(t), p=cutFile(root,'one');
  assert.throws(()=>freezeCuts([
    {path:p,label:'normal',split:'development'},
    {path:p,label:'normal',split:'development'}],path.join(root,'duplicates')),/duplicate frozen inputs/);
  const next=cut('one');next.state.events.push({type:'synthetic event'});
  const q=cutFile(root,'two',next);
  assert.throws(()=>freezeCuts([
    {path:p,label:'normal',split:'development'},
    {path:q,label:'problem',split:'holdout'}],path.join(root,'leak')),/task leaks/);
  assert.equal(fs.existsSync(path.join(root,'duplicates')),false);
  assert.equal(fs.existsSync(path.join(root,'leak')),false);
});

test('freeze stores independent inputs; replay preserves input and never marks offline tests promotable',t=>{
  const {root,runtime,candidate}=candidateFixture(t), p=cutFile(root,'cut');
  const original=fs.readFileSync(p), dest=path.join(root,'frozen');
  const manifest=freezeCuts([{path:p,label:'normal',split:'holdout'}],dest);
  write(p,{overwritten_source:true});
  assert.deepEqual(fs.readFileSync(path.join(dest,manifest.rows[0].path)),original);
  const result=replay(path.join(dest,'manifest.json'),candidate,runtime);
  assert.equal(result.passed,true);
  assert.equal(result.rows[0].changed,false);
  assert.equal(result.rows[0].synthetic,true);
  assert.equal(result.model_calls,0);assert.equal(result.gui_actions,0);
  assert.equal(result.promotable,false);assert.equal(result.real_model_validated,false);
  assert.deepEqual(fs.readFileSync(path.join(dest,manifest.rows[0].path)),original);
  assert.throws(()=>freezeCuts([],dest),/destination exists/);
});

test('replay rejects frozen input tampering before controller construction',t=>{
  const {root,runtime,candidate}=candidateFixture(t), p=cutFile(root,'cut'), dest=path.join(root,'frozen');
  const m=freezeCuts([{path:p,label:'problem',split:'development'}],dest);
  fs.appendFileSync(path.join(dest,m.rows[0].path),' ');
  assert.throws(()=>replay(path.join(dest,'manifest.json'),candidate,runtime),/frozen input drift/);
});

test('replay refuses a baseline schedule that differs from the captured production cut',t=>{
  const {root,runtime,candidate}=candidateFixture(t), value=cut('baseline-mismatch');
  value.baseline_schedule.plan=!value.baseline_schedule.plan;
  const p=cutFile(root,'cut',value), dest=path.join(root,'frozen');
  freezeCuts([{path:p,label:'problem',split:'development'}],dest);
  assert.throws(()=>replay(path.join(dest,'manifest.json'),candidate,runtime),/baseline.*(drift|mismatch)/i);
});

test('promotion refuses offline-only and all-synthetic evidence',t=>{
  const {candidate,offline,root}=receiptFixture(t);
  const result=promotionDecision(candidate,offline,null,root);
  assert.equal(result.accepted,false);
  assert.ok(result.reasons.includes('real_paired_validation_required'));
  const allSynthetic=structuredClone(offline);allSynthetic.rows.forEach(r=>r.synthetic=true);
  assert.ok(promotionDecision(candidate,allSynthetic,null,root).reasons.includes('real_normal_and_problem_holdouts_required'));
});

test('promotion rejects unknown charges, absent production gates, and unmeasured calls',t=>{
  const {candidate,offline,validation,root}=receiptFixture(t);
  validation.pairs[0].candidate.ledger_closed=false;
  validation.pairs[1].candidate.production_gate_pass=false;
  validation.pairs[1].candidate.model_calls=0;
  const result=promotionDecision(candidate,offline,validation,root);
  assert.equal(result.accepted,false);
  assert.ok(result.reasons.includes('invalid_or_unsettled_run'));
  assert.ok(result.reasons.includes('production_gate_or_engineering_failure'));
  assert.ok(result.reasons.includes('real_calls_required'));
});

test('promotion rejects official-score and cost regressions even when another task improves',t=>{
  const {candidate,offline,validation,root}=receiptFixture(t);
  validation.pairs[0].candidate.official_score=0;
  validation.pairs[1].candidate.total_cost=3;
  const result=promotionDecision(candidate,offline,validation,root);
  assert.equal(result.accepted,false);
  assert.ok(result.reasons.includes('official_score_regression'));
  assert.ok(result.reasons.includes('cost_regression'));
});

test('promotion rejects development leakage, mismatched bindings and duplicate tasks',t=>{
  const {candidate,offline,validation,root}=receiptFixture(t);
  offline.rows[0].task_id=candidate.support[0].task_id;
  validation.pairs[0].task_id=candidate.support[0].task_id;
  validation.pairs.push(structuredClone(validation.pairs[0]));
  validation.manifest_sha256=hash('another manifest');
  const result=promotionDecision(candidate,offline,validation,root);
  assert.equal(result.accepted,false);
  for(const reason of ['development_task_in_holdout','episode_holdout_required','duplicate_task','validation_binding_missing'])
    assert.ok(result.reasons.includes(reason),reason);
});

test('promotion hashes artifacts, rejects changed input pairing and requires measured benefit',t=>{
  const {candidate,offline,validation,root}=receiptFixture(t);
  for(const p of validation.pairs)p.candidate.total_cost=p.baseline.total_cost;
  validation.pairs[0].candidate.artifacts.initial_state.sha256=hash('different image');
  fs.appendFileSync(path.join(root,validation.pairs[1].candidate.artifacts.ledger.path),' ');
  const result=promotionDecision(candidate,offline,validation,root);
  assert.equal(result.accepted,false);
  for(const reason of ['artifact_hash_mismatch','input_hash_mismatch','no_measured_benefit'])
    assert.ok(result.reasons.includes(reason),reason);
});

test('registry shadow is observational, promotion requires acceptance, rollback clears activation',t=>{
  const {candidate,root}=candidateFixture(t), p=path.join(root,'registry.json');
  const shadow=registryUpdate(p,candidate,'shadow');
  assert.equal(shadow.active,null);assert.equal(shadow.shadow.candidate_id,candidate.id);
  assert.throws(()=>registryUpdate(p,candidate,'promote',{accepted:false,candidate_id:candidate.id}),/evidence rejected/);
  assert.equal(read(p).active,null);
  // Direct registry transition test uses an injected decision, not claimed model validation.
  const promoted=registryUpdate(p,candidate,'promote',{accepted:true,candidate_id:candidate.id,fixture_only:true});
  assert.equal(promoted.active.candidate_id,candidate.id);
  assert.throws(()=>registryUpdate(p,candidate,'rollback',{}),/reason required/);
  const rolled=registryUpdate(p,candidate,'rollback',{reason:'synthetic regression fixture'});
  assert.equal(rolled.active,null);assert.equal(rolled.history.length,2);
  assert.equal(rolled.history[1].previous.candidate_id,candidate.id);
});

test('synthetic fixtures of real-receipt schema admit consistent promotion and reject changed artifact facts',t=>{
  // This exercises the receipt contract with fabricated fixtures only. No model
  // or evaluator ran, and no acceptance is written to a production registry.
  const {root,candidate}=candidateFixture(t), manifestHash=hash('synthetic manifest');
  const save=(name,value,jsonl=false)=>{
    const p=path.join(root,'contract-fixtures',name+(jsonl?'.jsonl':'.json'));
    fs.mkdirSync(path.dirname(p),{recursive:true});
    fs.writeFileSync(p,jsonl?value.map(x=>JSON.stringify(x)).join('\n')+'\n':JSON.stringify(value));
    return {path:path.relative(root,p),sha256:hash(fs.readFileSync(p))};
  };
  const settings={solver_model:'synthetic-model',role_model:'synthetic-model',
    max_output_tokens:16384,reasoning_effort:null,temperature:0};
  const pairs=['normal','problem'].map(label=>{
    const task_id=`contract-holdout-${label}`;
    const initial=save(`${label}-initial`,{task_id,screenshot_sha256:hash(`synthetic-${label}`)});
    const arm=(name,cost)=>{
      const id=`${task_id}-${name}-request`,prefix=`${label}-${name}`;
      const cfg={...settings,task_id,...(name==='candidate'?{
        evolution_policy:candidate.policy,evolution_mode:'enforce',
        evolution_source_sha256:candidate.base_source_sha256,capture_evolution_cuts:true}: {})};
      return {ledger_closed:true,total_cost:cost,official_score:1,production_gate_pass:true,
        engineering_failure:false,model_calls:1,artifacts:{
          run_config:save(prefix+'-config',cfg),initial_state:initial,
          raw_responses:save(prefix+'-responses',[{id,choices:[{message:{role:'assistant',content:'synthetic response'}}]}],true),
          ledger:save(prefix+'-ledger',[{id,status:'reserved',charge_cny:cost},{id,status:'settled',charge_cny:cost}],true),
          production_gate:save(prefix+'-gate',{task_id,allowed:true,policy_hash:name==='candidate'?candidate.policy_hash:null}),
          official_result:save(prefix+'-official',{task_id,official_score:1,outcome_kind:'agent_completed'})}};
    };
    return {task_id,label,split:'holdout',synthetic:false,model_config_equal:true,
      initial_state_equal:true,baseline:arm('baseline',2),candidate:arm('candidate',1)};
  });
  const offline={candidate_sha256:hash(candidate),policy_hash:candidate.policy_hash,passed:true,
    manifest_sha256:manifestHash,rows:pairs.map(p=>({task_id:p.task_id,label:p.label,split:p.split,
        synthetic:false,invariant_pass:true,changed:true}))};
  const validation={candidate_sha256:hash(candidate),manifest_sha256:manifestHash,pairs};
  const good=promotionDecision(candidate,offline,validation,root);
    const inactive=structuredClone(offline);inactive.rows.forEach(r=>r.changed=false);
    assert.ok(promotionDecision(candidate,inactive,validation,root).reasons.includes('no_real_policy_activation'));
  assert.deepEqual(good.reasons,[]);assert.equal(good.accepted,true);

  const ledger=pairs[0].candidate.artifacts.ledger, ledgerPath=path.join(root,ledger.path);
  const originalLedger=fs.readFileSync(ledgerPath), rows=originalLedger.toString().trim().split('\n').map(JSON.parse);
  rows.at(-1).charge_cny=0.5;
  fs.writeFileSync(ledgerPath,rows.map(x=>JSON.stringify(x)).join('\n')+'\n');ledger.sha256=hash(fs.readFileSync(ledgerPath));
  const costMismatch=promotionDecision(candidate,offline,validation,root);
  assert.equal(costMismatch.accepted,false);
  assert.ok(costMismatch.reasons.includes('ledger_or_response_summary_mismatch'));
  assert.ok(!costMismatch.reasons.includes('artifact_hash_mismatch'));
  fs.writeFileSync(ledgerPath,originalLedger);ledger.sha256=hash(originalLedger);

  const official=pairs[1].candidate.artifacts.official_result, officialPath=path.join(root,official.path);
  const score=read(officialPath);score.official_score=0;
  fs.writeFileSync(officialPath,JSON.stringify(score));official.sha256=hash(fs.readFileSync(officialPath));
  const scoreMismatch=promotionDecision(candidate,offline,validation,root);
  assert.equal(scoreMismatch.accepted,false);
  assert.ok(scoreMismatch.reasons.includes('official_result_mismatch'));
  assert.ok(!scoreMismatch.reasons.includes('artifact_hash_mismatch'));
});
