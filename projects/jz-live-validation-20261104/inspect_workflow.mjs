import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
const root=path.dirname(fileURLToPath(import.meta.url));
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const reg=JSON.parse(fs.readFileSync(path.join(root,'registry-r5/experience-store.json')));
for(const v of Object.values(reg.versions).filter(v=>v.parent)) {
 const p=reg.versions[v.parent];const a=new Map(p.workflow.nodes.map(n=>[n.id,n])),b=new Map(v.workflow.nodes.map(n=>[n.id,n]));
 const changes=[...new Set([...a.keys(),...b.keys()])].filter(id=>JSON.stringify(stable(a.get(id)))!==JSON.stringify(stable(b.get(id))))
   .map(id=>({id,before:a.get(id)??null,after:b.get(id)??null}));
 if(changes.length)console.log(JSON.stringify({id:v.id,changes,experience_kinds:v.experiences.map(e=>e.kind)}));
}
const f=path.join(root,'workflow-evaluation-r5/worker/background-state.json');
if(fs.existsSync(f)) {const s=JSON.parse(fs.readFileSync(f));console.log(JSON.stringify({spent:s.spent_cny,reserved:s.reserved_cny,
 jobs:Object.values(s.jobs).map(j=>({id:j.id,candidate:j.candidate_id,status:j.status,reason:j.reason,
 attempts:j.attempts.map(a=>{
  const c=path.join(a.output_dir,'controller.json'),r=path.join(a.output_dir,'result.json');
  const state=fs.existsSync(c)?JSON.parse(fs.readFileSync(c)):null;
  const result=fs.existsSync(r)?JSON.parse(fs.readFileSync(r)):null;
  return {case:a.case_id,arm:a.arm,status:a.status,cost:a.cost_cny,step:state?.step,score:result?.official_score,agent_status:result?.agent_status};
 })}))}));}
