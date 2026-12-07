// Read-only receipt replay. Never calls a model or executes a recorded command.
import {readFileSync,writeFileSync,mkdirSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {Policy} from '../src/policy.mjs';
import {literalFileRead} from '../src/commands.mjs';
import {FullTask} from '../src/full-task.mjs';
const corpus=new URL('../verification/recent-trajectory-audit-20261202/corpus/',import.meta.url);
const out=new URL('../verification/v7-repair2-20261202/',import.meta.url);mkdirSync(out,{recursive:true});
const manifest=JSON.parse(readFileSync(new URL('manifest.json',corpus)));
const trials=manifest.trials.filter(t=>t.kind==='jobs'||t.kind==='historical_reference');
const originalNow=Date.now;let replayNow=0;Date.now=()=>replayNow;
const counts=xs=>Object.fromEntries([...new Set(xs)].map(x=>[x,xs.filter(y=>x===y).length]));
const rows=[];
try {
  for(const trial of trials) {
    const events=trial.event_files.flatMap(file=>readFileSync(new URL(file,corpus),'utf8').trim().split('\n')
      .filter(Boolean).map((line,i)=>({...JSON.parse(line),_source:file,_line:i+1})))
      .sort((a,b)=>String(a.time).localeCompare(String(b.time))||a.commitSeq-b.commitSeq||a.eventIndex-b.eventIndex);
    const policy=new Policy({semanticPlannerEnabled:true,shellReceipts:true});
    const evidence={},blocked=[],allowed=[];
    for(const e of events) {
      const time=Date.parse(e.time);if(Number.isFinite(time))replayNow=time;
      if(e.event==='monitor_review'&&e.review)policy.observeMonitor(e.review,evidence);
      if(e.event!=='outcome'||!e.evidence)continue;
      const r=e.evidence;if(!r.executed)continue;
      const c={name:r.tool??'bash',callId:r.callId??e.callId,arguments:r.arguments??{command:r.command}};
      const deps=Object.fromEntries((r.observedTargets??[]).map(p=>[p,r.dependenciesBefore?.[p]]));
      const d=policy.before(c,r.before,{dependencies:deps,reusable:literalFileRead(r.command??'')});
      const item={evidence_id:r.id,tool:c.name,source:e._source,line:e._line,reason:d.reason,
        historical_scope_changed:!!r.before?.startsWith('sha256:')&&r.before!==r.after,
        historical_public_check:r.checkStatus==='public_check_passed',
        command_sha256:createHash('sha256').update(r.command??JSON.stringify(c.arguments)).digest('hex')};
      if(!d.allowed){blocked.push({...item,command:r.command,evidence:d.evidence});continue;}
      policy.noteAction(c);policy.executionStep(c.callId);policy.state.next=Number(r.id.slice(1));
      policy.observe(c,r,r.before,r.after,deps);evidence[r.id]=r;allowed.push(item);
    }
    // Checkpoint restoration must preserve the task-level guard exactly.
    const restored=new Policy(policy.config,JSON.parse(JSON.stringify(policy.state)));
    const persistent=JSON.stringify(restored.guard.state)===JSON.stringify(policy.guard.state);
    if(!persistent)throw Error('guard checkpoint drift '+trial.trial);
    rows.push({trial:trial.trial,kind:trial.kind,task:trial.task,campaign:trial.campaign,arm:trial.row?.arm??'historical-v7',
      historical_reward:trial.row?.result?.reward??null,event_count:events.length,
      native_allowed:allowed.length,native_blocked:blocked.length,blocked_reasons:counts(blocked.map(r=>r.reason)),
      historical_changed_actions_blocked:blocked.filter(r=>r.historical_scope_changed),
      historical_public_checks_blocked:blocked.filter(r=>r.historical_public_check),
      native_edit_write_allowed:allowed.filter(r=>['edit','write'].includes(r.tool)).length,
      native_edit_write_blocked:blocked.filter(r=>['edit','write'].includes(r.tool)).length,
      task_guard_persisted:persistent,blocked});
  }
  // Actual production FullTask wiring: guard denial queues a replan and does
  // not mark the task complete or alter the request/time budget.
  const config={semanticPlannerEnabled:true,shellReceipts:true},full=new FullTask(config),policy=new Policy(config);
  full.planner.state.phase='solving';
  const c={name:'bash',callId:'repeat',arguments:{command:'python3 -c "print(6)"'}};
  for(let i=0;i<3;i++)policy.observe({...c,callId:'past'+i},{executed:true,complete:true,clean:true,exitCode:0,stdout:'6\n',stderr:''},'sha256:a','sha256:a');
  const budgetBefore=JSON.stringify(full.state.usage),d=full.before(c,policy,'sha256:a');
  const integration={guard_denied:d.allowed===false,replan_queued:full.planner.state.pending?.kind==='repeated_observation_loop',
    task_not_stopped:!['completed_publicly','incomplete_review_stalled'].includes(full.state.completion?.status),
    usage_not_changed:JSON.stringify(full.state.usage)===budgetBefore};
  if(!Object.values(integration).every(Boolean))throw Error('FullTask integration '+JSON.stringify(integration));
  const sources=Object.fromEntries(['observation-guard.mjs','policy.mjs','workspace.mjs','semantic-planner.mjs']
    .map(n=>[n,createHash('sha256').update(readFileSync(new URL('../src/'+n,import.meta.url))).digest('hex')]));
  const result={method:'All 21 recent jobs + 8 historical references; recorded timestamps drive Date.now. Only allowed calls receive their recorded outcome. No original command, model, hidden grader or paid API executed.',
    causal_limit:'Later archived events are conditional inputs after a suppressed action, not a newly solved counterfactual trajectory; blocked counts are not a success or token-saving estimate.',
    model_calls:0,commands_executed:0,trial_count:rows.length,sources,integration,
    total_allowed:rows.reduce((a,r)=>a+r.native_allowed,0),total_blocked:rows.reduce((a,r)=>a+r.native_blocked,0),
    changed_actions_blocked:rows.reduce((a,r)=>a+r.historical_changed_actions_blocked.length,0),
    public_checks_blocked:rows.reduce((a,r)=>a+r.historical_public_checks_blocked.length,0),rows};
  writeFileSync(new URL('all-trajectory-replay.json',out),JSON.stringify(result,null,2));
  console.log(JSON.stringify({...result,rows:rows.map(r=>({task:r.task,campaign:r.campaign,arm:r.arm,allowed:r.native_allowed,blocked:r.native_blocked,reasons:r.blocked_reasons,changed_blocked:r.historical_changed_actions_blocked.length,checks_blocked:r.historical_public_checks_blocked.length}))}));
} finally {Date.now=originalNow;}
