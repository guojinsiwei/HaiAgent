import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {execFileSync} from 'node:child_process';
import {read,write,hash,files,verifyCandidate,canonical} from '../evolution.mjs';
import {makeCut} from '../demo.mjs';
import {SUZController} from '../yz_source/src/controller.mjs';

const here=path.dirname(fileURLToPath(import.meta.url)),root=path.dirname(here);
const out=path.join(here,'results-final');
if(fs.existsSync(out))throw Error('Fresh test directory required; retain existing results');
const candidate=read(path.join(root,'artifacts/real-history-cycle/candidates/schedule-a51ac7a92e027bc6.json'));
verifyCandidate(candidate,path.join(root,'yz_source'));
fs.mkdirSync(out,{recursive:true});write(path.join(out,'candidate.json'),candidate);
const sourceRoot=path.resolve(root,'../yz-log-review-20261030/snapshot/attempts');
const history=[],inputs=[];
for(const [i,p] of files(sourceRoot,'controller.json').entries()){
  const raw=fs.readFileSync(p),s=JSON.parse(raw),relative=`inputs/${String(i).padStart(3,'0')}/controller.json`;
  const dest=path.join(out,relative);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,raw);
  const benchmark=p.split(/[\\/]/).find(x=>['osworld','webarena_verified'].includes(x))??'unknown';
  const evidence=Object.values(s.evidence??{}),receipts={};
  for(const e of evidence)receipts[e.receipt_status??'missing']=(receipts[e.receipt_status??'missing']??0)+1;
  const events=s.events??[],periodic=events.filter(e=>e.type==='semantic_replan_queued'&&e.trigger?.kind==='route_window');
  const concurrent=periodic.filter(e=>(s.feedback??[]).some(f=>f.role==='monitor'&&f.step===e.step&&f.verdict==='progress'&&f.latest_action?.outcome==='effective'));
  const record={task_id:s.taskId,benchmark,scope:candidate.policy.scope.benchmarks.includes(benchmark),
    evidence_count:evidence.length,receipts,necessary_receipt_condition_matches:evidence.filter(e=>e.receipt_status==='success').length,
    periodic_reviews:periodic.length,same_step_progress:concurrent.length,
    native_productive_continuations:events.filter(e=>e.type==='productive_route_continued').length,
    terminal_only:true,exact_replay_performed:false};
  const resultFile=path.join(path.dirname(p),'result.json');
  if(fs.existsSync(resultFile)){
    const result=read(resultFile);record.historical_official_score=result.official_score??null;
    record.historical_outcome=result.outcome_kind??null;
  }
  history.push(record);inputs.push({path:relative,source:p,sha256:hash(raw),task_id:s.taskId,benchmark});
}
write(path.join(out,'input-manifest.json'),{version:1,kind:'real_final_snapshots_necessary_condition_audit',inputs,
  limitations:['No pre-call controller reconstruction','No screenshots supplied to a model','History spans multiple releases and attempts']});
write(path.join(out,'history-results.json'),history);
execFileSync('python',['-B',path.join(here,'runner_probe.py'),path.join(out,'runner')],{stdio:'inherit'});
const runner=read(path.join(out,'runner/result.json'));
const differences=[];
for(const row of runner.rows){
  const status=row.agent_receipts[0].status;
  const cut=makeCut('synthetic-wiring-'+row.label,status);
  write(path.join(out,'controller-fixtures',row.label+'.json'),cut);
  const baseline=new SUZController({...cut.config,state:structuredClone(cut.state)}).schedule();
  for(const mode of ['shadow','enforce']){
    const c=new SUZController({...cut.config,state:structuredClone(cut.state),evolutionPolicy:candidate.policy,evolutionMode:mode});
    const actual=c.schedule(),decision=c.state.events.filter(e=>e.type==='evolution_schedule_decision').at(-1);
    if(canonical(actual)!==canonical(baseline))throw Error('Unknown receipt changed scheduling');
    if(decision.reason!=='execution_unconfirmed')throw Error('Unexpected guard reason: '+decision.reason);
    differences.push({case:row.label,mode,synthetic:true,receipt:status,baseline,actual,changed:false,decision});
  }
}
// Positive control proves code reachability only, never attributed to real environment.
const positive=makeCut('synthetic-positive','success');
const base=new SUZController({...positive.config,state:structuredClone(positive.state)}).schedule();
const c=new SUZController({...positive.config,state:structuredClone(positive.state),evolutionPolicy:candidate.policy,evolutionMode:'enforce'});
const changed=c.schedule();
if(base.plan!==true||changed.plan!==false)throw Error('Positive mechanism control failed');
write(path.join(out,'controller-fixtures/positive.json'),positive);
write(path.join(out,'controller-results.json'),{runner_derived_cases:differences,
  synthetic_positive:{baseline:base,actual:changed,changed:true,meaning:'mechanism only',next:'needs_interaction'}});
const scope=history.filter(r=>r.scope),sum=(rows,key)=>rows.reduce((n,r)=>n+r[key],0);
const result={candidate_id:candidate.id,verdict:'no_effect_in_current_osworld_runner',
  reason:'OSWorld run_task always supplies unknown after actions; candidate requires success on both E and transition receipts.',
  history:{attempts:history.length,unique_tasks:new Set(history.map(r=>r.benchmark+'/'+r.task_id)).size,
    evidence_rows:sum(history,'evidence_count'),scope_attempts:scope.length,scope_unique_tasks:new Set(scope.map(r=>r.task_id)).size,
    scope_evidence_rows:sum(scope,'evidence_count'),scope_success_receipts:sum(scope,'necessary_receipt_condition_matches'),
    scope_periodic_reviews:sum(scope,'periodic_reviews'),scope_same_step_progress:sum(scope,'same_step_progress'),
    scope_native_productive_continuations:sum(scope,'native_productive_continuations')},
  runner_cases:runner.rows.length,controller_comparisons:differences.length,schedule_changes:differences.filter(r=>r.changed).length,
  synthetic_positive_control_passed:true,real_model_calls:0,real_gui_actions:0,cost_cny:0,
  real_model_test_performed:false,full_episode_test_performed:false,formal_results_changed:false,
  recommendation:'Reject this candidate for the current runner. Redesign using available evidence or validate a genuinely supported receipt source; do not relabel unknown.'};
write(path.join(out,'RESULTS.json'),result);
console.log(JSON.stringify(result,null,2));
