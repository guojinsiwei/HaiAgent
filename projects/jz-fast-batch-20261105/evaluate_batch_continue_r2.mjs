import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {BackgroundWorker} from './runtime-r2/lib/background.mjs';

const root=path.dirname(fileURLToPath(import.meta.url)),out=path.join(root,'continuation-r2'),id=process.argv[2];
const read=file=>JSON.parse(fs.readFileSync(file));
const write=value=>fs.writeFileSync(path.join(out,'evaluation-result.json'),JSON.stringify(value,null,2)+'\n');
if(!/^[a-f0-9]{64}$/.test(id??''))throw Error('Explicit recorded candidate required');
if(fs.existsSync(path.join(root,'USER-STOP.json')))throw Error('User stop');
const config=read(path.join(out,'background.json'));
if(config.workspace!==path.join(out,'evaluation')||config.suite!==path.join(out,'suite.json')||config.budget_cny!==10)
  throw Error('Unexpected continuation evaluation configuration');
const audit=spawnSync(config.python,[path.join(root,'audit_suite_r2.py'),id,
  '--config',path.join(out,'background.json'),'--suite',config.suite,
  '--output',path.join(out,'sampling-audit'),'--workspace',config.workspace],{cwd:root,encoding:'utf8',timeout:300000});
fs.writeFileSync(path.join(out,'audit.stdout.log'),audit.stdout??'');
fs.writeFileSync(path.join(out,'audit.stderr.log'),audit.stderr??'');
if(audit.status!==0){
  write({candidate_id:id,status:'blocked_sampling',reason:'Native sample audit must pass before paid evaluation',
    detail:(audit.stderr??audit.error?.message??'').slice(-6000)});
  process.exit(0);
}
if(fs.existsSync(path.join(root,'USER-STOP.json')))throw Error('User stop');
const worker=new BackgroundWorker(config);
worker.acquire();
try{
  worker.initialize();worker.discover();
  const job=Object.values(worker.state.jobs).find(row=>row.candidate_id===id);
  if(!job||job.status!=='queued'||job.attempts.length)throw Error('Fresh candidate job required');
  await worker.process(job);
  write({candidate_id:id,status:job.status,reason:job.reason,report_id:job.report_id});
}finally{worker.release();}
