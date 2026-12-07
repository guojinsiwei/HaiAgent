// Read-only replay of saved state; no LLM, native task commands, or server writes.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { FullTask } from '../../src/full-task.mjs';
import { Policy } from '../../src/policy.mjs';
import { buildContext } from '../../src/structured-context.mjs';
const out=path.dirname(fileURLToPath(import.meta.url));
const corpus=path.join(out,'corpus');
const manifest=JSON.parse(fs.readFileSync(path.join(corpus,'manifest.json'),'utf8'));
const rows=[];
for(const trial of manifest.trials){
  const dir=path.join(corpus,trial.relative,'agent/live/kz');
  if(!fs.existsSync(dir))continue;
  const files=fs.readdirSync(dir),events=[];
  const checkpoints=[];
  for(const file of files){
    if(file.endsWith('.jsonl'))for(const line of fs.readFileSync(path.join(dir,file),'utf8').split('\n').filter(Boolean))events.push({...JSON.parse(line),file: path.relative(out,path.join(dir,file))});
    else if(file.endsWith('.json')){const d=JSON.parse(fs.readFileSync(path.join(dir,file),'utf8'));if(d.full)checkpoints.push(d);}
  }
  events.sort((a,b)=>(a.time??'').localeCompare(b.time??'')||(a.commitSeq??0)-(b.commitSeq??0)||(a.eventIndex??0)-(b.eventIndex??0));
  checkpoints.sort((a,b)=>b.commitSeq-a.commitSeq);
  const cp=checkpoints[0];
  if(!cp)continue;
  const critic=[];
  for(const e of events.filter(e=>e.event==='role_request'&&e.role==='critic')){
    const input=e.payload;
    if(!input.scope)continue;
    const response=events.find(x=>x.event==='role_response'&&x.sessionId===e.sessionId);
    const verdict=events.find(x=>x.event==='cli_critic_review'&&x.commitSeq>e.commitSeq);
    const valid=input.evidence.filter(r=>r.current===true&&r.executed===true&&r.complete===true&&r.clean===true&&r.exitCode===0&&!/^\s*(?:echo|true|ls|pwd)\b/.test(r.command??''));
    critic.push({request_commit:e.commitSeq,hostSeq:e.hostSeq,source:e.file,scope:input.scope,valid_receipt_ids:valid.map(x=>x.id),pending_goals:input.pending_subgoals?.length??0,acceptance_impossible_at_request:!valid.length||(input.pending_subgoals?.length??0)>0||(input.delivery?.missing?.length??0)>0||(input.delivery?.unverified?.length??0)>0,review:verdict,model_output:response?.output});
  }
  const config={semanticPlannerEnabled:true,shellReceipts:true};
  const panels={};
  for(const [name,maxChars,reserve] of [['v7',24000,8000],['compact',8000,2000]]){
    const task=new FullTask(config,structuredClone(cp.full));
    const policy=new Policy(config,structuredClone(cp.state));
    const panel=buildContext(task,policy,maxChars,reserve);
    panels[name]={chars:panel.text.length,budget:maxChars,exceeds_requested_budget:panel.text.length>maxChars,visible_evidence:panel.result.evidence.map(x=>x.id),omissions:panel.result.displayOmissions,section_chars:Object.fromEntries(Object.entries(panel.result).map(([k,v])=>[k,JSON.stringify(v)?.length??0]).sort((a,b)=>b[1]-a[1]).slice(0,7))};
  }
  rows.push({trial:trial.relative,kind:trial.kind,task:trial.task,arm:trial.row?.arm,events:events.length,checkpoint_commit:cp.commitSeq,last_event:events.at(-1)?.event,persisted_completion:cp.full.completion,critic,panels,criticism_errors:events.filter(e=>['critic_unavailable','critic_protocol_error','critic_plan_needs_followup'].includes(e.event)).map(e=>({source:e.file,commitSeq:e.commitSeq,hostSeq:e.hostSeq,event:e.event,error:e.error,errors:e.errors,preflight:e.preflight}))});
}
fs.writeFileSync(path.join(out,'critic-context-evidence.json'),JSON.stringify({scope:manifest.scope,method:'All saved terminal task checkpoints and all Critic requests/events inspected. Context panels reconstructed from the saved final state with V7 defaults and semanticPlannerEnabled/shellReceipts true; these are offline projections, not captured historic request text.',rows},null,2));
console.log(JSON.stringify({rows:rows.length,cli_reviews:rows.reduce((n,r)=>n+r.critic.length,0),acceptance_impossible_before_call:rows.reduce((n,r)=>n+r.critic.filter(x=>x.acceptance_impossible_at_request).length,0),candidate_panels:rows.filter(r=>r.arm==='hld-new'&&r.kind==='jobs').map(r=>({task:r.task,panels:r.panels,persisted_completion:r.persisted_completion.status,last_event:r.last_event}))},null,2));
