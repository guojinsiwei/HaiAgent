// Bounded entry point: explicit candidate only, with a free coverage option.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {BackgroundWorker} from './runtime-r6/lib/background.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const stable=x=>Array.isArray(x)?x.map(stable):x&&typeof x==='object'?Object.fromEntries(Object.keys(x).sort().map(k=>[k,stable(x[k])])):x;
const graphKey=x=>JSON.stringify(stable(x));
const [mode,id]=process.argv.slice(2);
if(!['probe','evaluate'].includes(mode)||!/^([a-f0-9]{64})$/.test(id??''))
  throw Error('Usage: targeted_workflow_r6.mjs probe|evaluate EXPLICIT_CANDIDATE_ID');
const old=new Set(JSON.parse(fs.readFileSync(path.join(root,'migration-r6.json'))).original_candidates_preserved.map(r=>r.version_id));
if(old.has(id))throw Error('Old candidate excluded from this efficiency experiment');
const worker=new BackgroundWorker(JSON.parse(fs.readFileSync(path.join(root,'workflow-evaluation-r6/background.json'))));
worker.acquire();
try {
  worker.initialize();worker.discover();
  const reg=worker.store.read(),v=reg.versions[id];
  if(!v||v.parent!==reg.active||v.quarantined||JSON.stringify(v.workflow)===JSON.stringify(reg.versions[v.parent].workflow))
    throw Error('Explicit new changed workflow required');
  if([...old].some(previous=>graphKey(reg.versions[previous].workflow)===graphKey(v.workflow)))
    throw Error('Previously tested or unchanged graph excluded even if experiences differ');
  const job=Object.values(worker.state.jobs).find(j=>j.candidate_id===id);
  if(!job||job.status!=='queued')throw Error('Target job not queued: '+JSON.stringify(job));
  if(mode==='probe') {
    const covered=await worker.coveragePass(job,path.join(worker.workspace,'jobs',job.id),reg);
    console.log(JSON.stringify({candidate_id:id,paid_calls:0,covered,status:job.status,reason:job.reason}));
  } else {
    await worker.process(job);
    console.log(JSON.stringify({candidate_id:id,status:job.status,reason:job.reason,report_id:job.report_id}));
  }
} finally {worker.release();}
