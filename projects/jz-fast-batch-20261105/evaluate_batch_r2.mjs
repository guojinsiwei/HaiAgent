import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {BackgroundWorker} from './runtime-r2/lib/background.mjs';
const root=path.dirname(fileURLToPath(import.meta.url)),id=process.argv[2];
if(!/^[a-f0-9]{64}$/.test(id??''))throw Error('Explicit candidate required');
if(fs.existsSync(path.join(root,'USER-STOP.json')))throw Error('User stop');
// Validate sample labels against accepted native feedback before any paid arm.
// Frozen runtime, source traces, candidate and accounting remain untouched.
const configuration=JSON.parse(fs.readFileSync(path.join(root,'background-r2.json')));
const audit=spawnSync(configuration.python,[path.join(root,'audit_suite_r2.py'),id],{cwd:root,encoding:'utf8',timeout:300000});
if(audit.status!==0){
  fs.writeFileSync(path.join(root,'evaluation-result-r2.json'),JSON.stringify({candidate_id:id,status:'blocked_sampling',
    reason:'Native baseline sample audit must pass before paid evaluation',detail:(audit.stderr??audit.error?.message??'').slice(-3000)},null,2));
  process.exit(0);
}
const worker=new BackgroundWorker(JSON.parse(fs.readFileSync(path.join(root,'background-r2.json'))));
worker.acquire();
try{
  worker.initialize();worker.discover();
  const job=Object.values(worker.state.jobs).find(j=>j.candidate_id===id);
  if(!job||job.status!=='queued')throw Error('Candidate job not queued');
  await worker.process(job);
  fs.writeFileSync(path.join(root,'evaluation-result-r2.json'),JSON.stringify({candidate_id:id,status:job.status,reason:job.reason,report_id:job.report_id},null,2));
}finally{worker.release();}
