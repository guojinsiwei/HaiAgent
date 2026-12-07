import fs from 'node:fs';
import {createHash} from 'node:crypto';
const load=relative=>JSON.parse(fs.readFileSync(new URL(relative,import.meta.url),'utf8'));
const original=load('../offline-repair-20261202/suite-comparison.json');
const sha=file=>createHash('sha256').update(fs.readFileSync(new URL(file,import.meta.url))).digest('hex');
const dep=name=>({name,version:'0.2.0-rc.2',path:`projects/kz-dsh/node_modules/@deepseek-ai/${name}`,sha256:sha(`../../../projects/kz-dsh/node_modules/@deepseek-ai/${name}/lib/index.js`),
  additional_copies:[`projects/dsh-baselines/node_modules/@deepseek-ai/${name}`,`projects/kz-dsh-ec2-engineering-20261015/node_modules/@deepseek-ai/${name}`],
  caveat:'Existing read-only package found; current HLD_cli node_modules junction resolves to THLD_v2 and lacks this package. Parent is arranging a test-only resolver; no package was downloaded or modified.'});
const rows=original.candidate.failures.map(f=>{
  const name=f.replace(/^✖ /u,'');let category,change,verification;
  if(name.includes('deployment-config')){
    category='missing_test_fixture';change='Restore byte-identical frozen V7 prepare-config.mjs/kz.patch.yml/transport.patch.yml under tests/fixtures/v7-deployment; assert actual frozen maxRequests=400 rather than stale800. No production configuration change.';verification='legacy-targeted.txt: all three config semantics tests pass';
  }else if(/repair3\.test|shell-integration-repair5\.test|transport-recovery\.test/u.test(name)){
    category='missing_local_runtime_dependency';change='Preserve failing integration assertions. Move import to dependent tests in repair3 and transport-recovery so independent ledger, permission, native retry, and protocol assertions execute. Three write-only permission tests explicitly omit unused job registry.';verification='legacy-targeted.txt: repair3 leaves four real background registry dependency failures. legacy-expanded.txt: generic transport tests pass, two actual Messages parser cases require dsh-llm-deepseek. shell integration still requires jobs-local.';
  }else if(name.startsWith('AUDIT rollback')){
    category='production_mechanism_failure_under_investigation';change='No weakened assertion: restore helper executed twice where one expected. Parent assigned independent rollback investigation.';verification='legacy-expanded.txt reproduces restoreExecutions=2 expected1; do not count as accepted';
  }else if(name.includes('unavailable Critic fallback')||name.startsWith('EC2 official loop:')){
    category='stale_terminal_status_fixture';change='Match current incomplete_review_stalled status; preserve solver activity, exact review count, nonacceptance, and request accounting assertions.';verification='legacy-expanded.txt: pass';
  }else if(name.includes('rejects composite check')||name.startsWith('REPAIR4 repeatedly')){
    category='stale_bounded_format_retry_fixture';change='Current V7 protocol allows one format repair retry. Assert exactly two Critic requests and still zero shell executions, repair_check status, no success, and bounded solver/review counts.';verification='legacy-expanded.txt: pass';
  }else if(name.startsWith('EC')&&!name.includes('official loop: unavailable')){
    category='stale_stable_obligation_protocol_fixture';change='Supply explicit stable obligation_id and public requirement binding. Three-review fixture supplies two distinct obligations, still requires both to close through mapped receipts. Legacy repeated freeform exact text remains covered; a new ambiguous freeform concern remains a rejection negative case. All closure negatives retained.';verification='legacy-targeted.txt: review-policy/evidence-control pass; legacy-expanded.txt: three substantive native reviews pass';
  }else if(name.startsWith('R5 exploration:')){
    category='stale_probe_clock_fixture';change='Call executionStep with explicit probe classification; default auxiliary calls must not consume probe budget. Existing eight-probe and four-step assertions unchanged.';verification='legacy-targeted.txt: pass';
  }else if(name==='proof is bound to exact native arguments, one-shot'){
    category='stale_semantic_probe_protocol_fixture';change='Provide current changed_dimensions and scalar measurement supports/refutes contract; exact argument and one-shot negative assertions unchanged.';verification='legacy-targeted.txt: policy tests pass';
  }else if(/matching support|opposing results|real result is written|result memory stays|routine actions|uncertain core/u.test(name)){
    category='stale_semantic_probe_protocol_fixture';change='Use actual scalar measurement receipts and explicit result_decision consumption. Literal marker-only, ambiguous, incomplete and error outcomes retain negative assertions. Independent probe-budget test sets auxiliary budget64 so thirty auxiliary actions do not trigger the separate total-action cap16.';verification='legacy-targeted.txt: exploration-learning pass';
  }else throw Error('Unclassified original failure: '+name);
  return {name,category,change,verification};
});
const counts=Object.fromEntries([...new Set(rows.map(r=>r.category))].map(k=>[k,rows.filter(r=>r.category===k).length]));
const result={original_suite:original.candidate.counts,scope:'All 34 original inherited broad failures classified. File-level import failures expanded into actual tests; aggregate totals are therefore not directly interchangeable.',
  remote_model_calls:0,new_skips:0,assertions_deleted:0,original_platform_skips:'Existing Linux-only shell cases remain Windows skips; no new skip introduced.',
  frozen_baseline_modified:false,classification_counts:counts,rows,dependencies:[dep('dsh-jobs-local'),dep('dsh-llm-deepseek')],
  verification:{'legacy-targeted.txt':{tests:155,pass:151,fail:4,skipped:0,remaining:'four real DSH jobs-local tests, exact module-not-found errors'},
    'legacy-expanded.txt':{tests:128,pass:117,fail:10,skipped:1,note:'Before three write-only fixtures removed unused registry dependency; remaining at this snapshot: rollback1, jobs7, provider2'},
    'context-final.txt':{tests:40,pass:40,fail:0,skipped:0},
    'context-replay.json':'Five real full checkpoints retain original task and two observed receipts at <=8000 characters'},
  additional_real_regressions_caught:[{failure:'Bounded context projection omitted subgoal_controller.verification_candidates',fix:'Restore compact subgoal/evidence/ref linkage and retain full exact arguments in history',verification:'context-final.txt: original 100K candidate assertion passes'},
    {failure:'Compact projection omitted exploration.results',fix:'Preserve measured result/status/applicability/next action before route narrative',verification:'legacy-targeted.txt and context-final.txt'}],
  acceptance:'Do not describe unchanged original failure count as acceptance. The rollback assertion and dependency-specific real integration must be resolved or explicitly reported separately before broad-suite acceptance.'};
fs.writeFileSync(new URL('baseline-test-triage.json',import.meta.url),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify(counts));
