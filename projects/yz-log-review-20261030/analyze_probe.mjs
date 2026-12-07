import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {validateVerdict} from '../KaM-critic-conditions-20261030/src/hld-critic.mjs';
const root=path.join(path.dirname(fileURLToPath(import.meta.url)),'live-probe');
const data=JSON.parse(fs.readFileSync(path.join(root,'probe-results.json')));
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const responses=fs.readFileSync(path.join(root,'accounting/model-responses.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
const ledger=fs.readFileSync(path.join(root,'accounting/cost-ledger.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
const settled=Object.fromEntries(ledger.filter(r=>r.status==='settled').map(r=>[r.id,r]));
const rows=[];
for(const r of data.records) {
  const dir=path.join(root,'probe',r.task,r.variant);
  if(r.error){rows.push(r);continue;}
  const state=read(path.join(dir,'state.json'));
  let valid=true,error=null;
  try {
    if(r.decision==='retrieve') {
      const ids=r.verdict.frame_ids;
      if(!ids?.length||!ids.every(id=>state.frames.some(f=>f.id===id))||
          !ids.some(id=>!state.supplied.critic.frame_ids.includes(id)))throw new Error('invalid/redundant retrieval');
    } else {
      // Mirror production normalize_role_value: only missing answer revision metadata.
      const value=structuredClone(r.verdict);
      for(const a of value.assessments??[])if(a.basis==='answer'&&!Object.hasOwn(a,'answer_revision'))
        a.answer_revision=state.supplied.critic.answer_revision;
      validateVerdict(value,state,state.verification);
    }
  }catch(e){valid=false;error=e.message;}
  const raw=read(path.join(dir,'response.json')).raw;
  const archived=responses.find(x=>x.choices?.[0]?.message?.content===raw);
  if(!archived)throw new Error('cannot match response to metered usage');
  rows.push({...r,protocol_valid:valid,protocol_error:error,call_id:archived.id,
    usage:archived.usage,charge:settled[archived.id]?.charge_cny,
    cited_missing:r.verdict.task_audit?.unverified??[],
    unresolved_goals:(r.verdict.assessments??[]).filter(a=>a.status!=='met').map(a=>({id:a.id,status:a.status,
      reason:a.reason,next_step:a.next_step}))});
}
const summary={};
for(const variant of ['old','new']) {
  const rs=rows.filter(r=>r.variant===variant);
  summary[variant]={calls:rs.length,
    successes:{n:rs.filter(r=>r.group==='retained_success').length,
      accepted:rs.filter(r=>r.group==='retained_success'&&r.decision==='accept').length,
      valid_accepts:rs.filter(r=>r.group==='retained_success'&&r.decision==='accept'&&r.protocol_valid).length},
    diagnostic_decisions:Object.fromEntries(rs.filter(r=>r.group==='diagnostic_gap').map(r=>[r.task,r.decision??r.error])),
    protocol_errors:rs.filter(r=>r.protocol_valid===false).map(r=>({task:r.task,error:r.protocol_error})),
    prompt_tokens:rs.reduce((s,r)=>s+(r.usage?.prompt_tokens??0),0),
    output_tokens:rs.reduce((s,r)=>s+(r.usage?.completion_tokens??0),0),
    charge:rs.reduce((s,r)=>s+(r.charge??0),0)};
}
const paired=[...new Set(rows.map(r=>r.task))].map(task=>{
  const old=rows.find(r=>r.task===task&&r.variant==='old'),fresh=rows.find(r=>r.task===task&&r.variant==='new');
  return {task,group:old?.group,old:old?.decision??old?.error,new:fresh?.decision??fresh?.error,
    equal_payload:old?.payload_sha256===fresh?.payload_sha256,
    equal_frame_ids:JSON.stringify(old?.frames)===JSON.stringify(fresh?.frames)};
});
if(paired.some(r=>!r.equal_payload||!r.equal_frame_ids))throw new Error('paired evidence mismatch');
const repeats=read(path.join(root,'repeat-results.json'));
const repeatRows=repeats.records.map(r=>{
  const state=read(path.join(root,'probe',r.task,r.variant,'state.json'));
  const value=structuredClone(r.verdict);
  for(const a of value?.assessments??[])if(a.basis==='answer'&&!Object.hasOwn(a,'answer_revision'))
    a.answer_revision=state.supplied.critic.answer_revision;
  try{validateVerdict(value,state,state.verification);return {...r,protocol_valid:true};}
  catch(e){return {...r,protocol_valid:false,protocol_error:e.message};}
});
const repeated={};
for(const task of ['269','282']) {
  repeated[task]={};
  for(const variant of ['old','new']) {
    const rs=[...rows.filter(r=>r.task===task&&r.variant===variant),...repeatRows.filter(r=>r.task===task&&r.variant===variant)];
    repeated[task][variant]={n:rs.length,accepted:rs.filter(r=>r.decision==='accept').length,
      flagged_gap:rs.filter(r=>['revise','insufficient'].includes(r.decision)).length,
      protocol_valid:rs.filter(r=>r.protocol_valid).length};
  }
}
const out={summary,paired,initial_spent:data.spent,initial_calls:data.calls,
  total_spent:repeats.spent,total_calls:repeats.calls,finished:data.finished&&repeats.finished,rows,repeatRows,repeated,
  initial_charge_increase_pct:100*(summary.new.charge/summary.old.charge-1),
  scope:'Single-sample fixed-evidence Critic ablation, same GLM and token cap; not end-to-end task success.'};
fs.writeFileSync(path.join(path.dirname(root),'live-probe-analysis.json'),JSON.stringify(out,null,2));
console.log(JSON.stringify({...out,rows:undefined},null,2));
