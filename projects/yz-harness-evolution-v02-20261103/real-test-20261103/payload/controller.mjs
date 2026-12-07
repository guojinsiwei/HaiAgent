import fs from 'node:fs';import path from 'node:path';import readline from 'node:readline';import {pathToFileURL} from 'node:url';
import {EvolutionScheduler} from './evolution-policy.mjs';
process.env.HLD_PLANNER_PROTOCOL='2';
const [code,fixture]=process.argv.slice(2);
const {SUZController}=await import(pathToFileURL(path.join(code,'src/controller.mjs')));
const cfg=JSON.parse(fs.readFileSync(path.join(fixture,'config.json')));
const state=JSON.parse(fs.readFileSync(path.join(fixture,'controller.json')));
const c=new SUZController({taskId:state.taskId,instruction:state.instruction,state,
 hldCritic:cfg.hld_critic??false,plannerContract:cfg.planner_contract??false,
 reliableEvidence:cfg.reliable_evidence??false,structuredContext:cfg.structured_context??false,
 routeExecution:cfg.route_execution??false,hldControls:cfg.hld_controls??false,
 goalPolicyV061:cfg.goal_policy_v061??false,
 contextBudget:{maxChars:cfg.context_max_chars??24000,memoryChars:cfg.context_memory_chars??8000},
 semanticCompletionAudit:cfg.semantic_completion_audit??false,
 activeVerification:cfg.active_verification??true,adaptiveRecovery:cfg.adaptive_recovery??false,
 routeFeedback:cfg.route_feedback??true,monitorEvery:cfg.monitor_every??2,routeWindow:cfg.route_window??8});
c.restoreFrames([...state.frames,...(state.transientFrames??[])].map(f=>({...f,
 base64:fs.readFileSync(path.join(fixture,'frames',f.id+'.png')).toString('base64')})));
for await(const line of readline.createInterface({input:process.stdin})) {
 try {
  const r=JSON.parse(line);let v;
  if(r.op==='snapshot')v=c.snapshot();
  else if(r.op==='context')v=c.context(r.role,r.stage);
  else if(r.op==='apply')v=c.apply(r.role,r.value,r.stage);
  else if(r.op==='error')v=c.roleError(r.role,r.reason);
  else if(r.op==='compare_schedule') {
    const baseline=c.schedule(), before=c.snapshot();
    const overlay=new EvolutionScheduler(c,{policy:{schema_version:2,kind:'defer_observed_progress_review',max_deferrals:1,scope:{benchmarks:['osworld']}},mode:'enforce',benchmark:'osworld'});
    const candidate=overlay.apply(c,baseline);
    const after=c.snapshot();
    v={baseline,candidate,changed:JSON.stringify(baseline)!==JSON.stringify(candidate),
      decision:after.events.findLast(e=>e.type==='evolution_schedule_decision'),
      evidence_unchanged:JSON.stringify(before.evidence)===JSON.stringify(after.evidence)&&JSON.stringify(before.transitions)===JSON.stringify(after.transitions)};
  }
  else throw Error('Only frozen local role operations are allowed');
  process.stdout.write(JSON.stringify({ok:true,result:v??null})+'\n');
 } catch(e){process.stdout.write(JSON.stringify({ok:false,error:e.message})+'\n');}
}
