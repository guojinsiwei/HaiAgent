// One explicit candidate, native local/task gates, no background polling daemon.
import fs from 'node:fs';
import path from 'node:path';
import {BackgroundWorker} from '../../lib/background.mjs';
const [configFile,id,stopRoot]=process.argv.slice(2);
if(!/^[a-f0-9]{64}$/.test(id??''))throw Error('Explicit candidate required');
const stopped=()=>['USER-STOP.json','STOP-REQUEST.json'].some(n=>fs.existsSync(path.join(stopRoot,n)));
if(stopped())throw Error('User stop');
const config=JSON.parse(fs.readFileSync(configFile));
const worker=new BackgroundWorker(config);
const nativeStopped=worker.stopped.bind(worker);
worker.stopped=()=>stopped()||nativeStopped();
worker.acquire();
try {
  worker.initialize();worker.discover();
  const job=Object.values(worker.state.jobs).find(j=>j.candidate_id===id);
  if(!job)throw Error('Candidate not eligible for evaluation');
  if(job.status==='queued')await worker.process(job);
  fs.writeFileSync(path.join(path.dirname(configFile),'evaluation-result.json'),JSON.stringify({
    candidate_id:id,status:job.status,reason:job.reason,report_id:job.report_id},null,2));
} finally {worker.release();}
