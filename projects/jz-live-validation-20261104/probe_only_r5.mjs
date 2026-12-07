import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
import {BackgroundWorker} from './runtime-r5/lib/background.mjs';
const root=path.dirname(fileURLToPath(import.meta.url));
const worker=new BackgroundWorker(JSON.parse(fs.readFileSync(path.join(root,'workflow-evaluation-r5/background.json'))));
worker.acquire();
try {
 worker.initialize();worker.discover();
 const reg=worker.store.read();const job=Object.values(worker.state.jobs).find(j=>j.workflow_changed);
 if(!job)throw Error('no workflow candidate');
 const passed=await worker.coveragePass(job,path.join(worker.workspace,'jobs',job.id),reg);
 console.log(JSON.stringify({paid_calls:0,coverage_passed:passed,status:job.status,reason:job.reason}));
}finally{worker.release();}
