import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {validateVerdict} from '../KaM-critic-repair-hints-20261030/src/hld-critic.mjs';
const R=path.dirname(fileURLToPath(import.meta.url)),root=path.join(R,'live-probe');
const read=p=>JSON.parse(fs.readFileSync(p,'utf8'));
const data=read(path.join(root,'repair-hints-results.json'));
const responses=fs.readFileSync(path.join(root,'accounting/model-responses.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
const ledger=fs.readFileSync(path.join(root,'accounting/cost-ledger.jsonl'),'utf8').trim().split('\n').map(JSON.parse);
const settled=Object.fromEntries(ledger.filter(r=>r.status==='settled').map(r=>[r.id,r]));
const rows=data.records.map(row=>{
  if(row.error)return row;
  const state=read(path.join(root,'probe',row.task,'new/state.json'));
  const value=structuredClone(row.verdict);
  for(const a of value.assessments??[])if(a.basis==='answer'&&!Object.hasOwn(a,'answer_revision'))
    a.answer_revision=state.supplied.critic.answer_revision;
  let valid=true,error=null;
  try{validateVerdict(value,state,state.verification);}catch(e){valid=false;error=e.message;}
  const raw=read(path.join(root,'repair-hints',row.task,String(row.repeat),row.variant,'response.json')).raw;
  const previousCalls=data.calls-data.records.length;
  const matches=responses.filter(r=>r.id>previousCalls&&r.choices?.[0]?.message?.content===raw);
  if(!matches.length)throw new Error('Missing response usage');
  // Identical repeated text can match multiple requests; do not guess cost attribution.
  const meter=matches.length===1?matches[0]:null;
  return {...row,protocol_valid:valid,protocol_error:error,call_id:meter?.id,
    charge:meter?settled[meter.id].charge_cny:null,usage:meter?.usage,
    possible_call_ids:matches.map(r=>r.id)};
});
const summary={};
for(const task of ['439','147']) {
  summary[task]={};
  for(const variant of ['old_hint','new_hint']) {
    const rs=rows.filter(r=>r.task===task&&r.variant===variant);
    summary[task][variant]={n:rs.length,valid:rs.filter(r=>r.protocol_valid).length,
      valid_accepts:rs.filter(r=>r.protocol_valid&&r.decision==='accept').length,
      decisions:rs.map(r=>r.decision??r.error),errors:rs.map(r=>r.protocol_error).filter(Boolean),
      cost:rs.every(r=>Number.isFinite(r.charge))?rs.reduce((s,r)=>s+r.charge,0):null};
  }
}
const previousCalls=data.calls-data.records.length;
const phaseRows=Object.values(settled).filter(r=>r.id>previousCalls);
if(phaseRows.length!==data.records.length)throw new Error('Incomplete settlement accounting');
const charged=phaseRows.reduce((s,r)=>s+r.charge_cny,0);
const out={summary,rows,new_calls:data.records.length,total_calls:data.calls,
  new_spend:charged,cumulative_spend:data.spent,finished:data.finished,
  scope:'Same frozen failed verdict, images, initial Critic criteria and model. Only repair feedback differs; no GUI action or rescoring.'};
fs.writeFileSync(path.join(R,'repair-hints-analysis.json'),JSON.stringify(out,null,2));
console.log(JSON.stringify({...out,rows:undefined},null,2));
