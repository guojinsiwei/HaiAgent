import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {BackgroundWorker} from './runtime/lib/background.mjs';
const root=path.dirname(fileURLToPath(import.meta.url)),id=process.argv[2];
if(!/^[a-f0-9]{64}$/.test(id??''))throw Error('Explicit candidate required');
if(fs.existsSync(path.join(root,'USER-STOP.json')))throw Error('User stop');
const worker=new BackgroundWorker(JSON.parse(fs.readFileSync(path.join(root,'background.json'))));
worker.acquire();
try{
  worker.initialize();worker.discover();
  const job=Object.values(worker.state.jobs).find(j=>j.candidate_id===id);
  if(!job||job.status!=='queued')throw Error('Candidate job not queued');
  await worker.process(job);
  fs.writeFileSync(path.join(root,'evaluation-result.json'),JSON.stringify({candidate_id:id,status:job.status,reason:job.reason,report_id:job.report_id},null,2));
}finally{worker.release();}
