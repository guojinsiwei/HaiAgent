import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {BackgroundWorker} from './runtime-r5/lib/background.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const config=JSON.parse(fs.readFileSync(path.join(root,'workflow-evaluation-r5/background.json')));
const worker=new BackgroundWorker(config);
worker.acquire();
try {
  worker.initialize();worker.discover();
  const registry=worker.store.read();
  const candidates=Object.values(registry.versions).filter(v=>v.parent===registry.active&&
    JSON.stringify(v.workflow)!==JSON.stringify(registry.versions[v.parent].workflow)&&!v.quarantined);
  if(!candidates.length)throw Error('No model-generated changed workflow candidate; no paid arms launched');
  const candidate=candidates[0];
  const job=Object.values(worker.state.jobs).find(j=>j.candidate_id===candidate.id);
  if(!job||job.status!=='queued')throw Error('workflow candidate not admissible: '+JSON.stringify(job));
  await worker.process(job);
  console.log(JSON.stringify({candidate_id:candidate.id,status:job.status,reason:job.reason,report_id:job.report_id}));
} finally {worker.release();}
