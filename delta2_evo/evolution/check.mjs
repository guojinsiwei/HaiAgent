import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {digest} from '../src/policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {collect} from './receipts.mjs';
import {protocolId} from './protocol.mjs';
const [root,attempt,mode]=process.argv.slice(2);
const read=file=>JSON.parse(readFileSync(file,'utf8'));
const job=read(join(attempt,'job.json'));
if(job.source!==workflowSourceIdentity().sourceHash || job.protocol!==protocolId() ||
   !read(join(root,'pending.json')).some(j=>digest(j)===digest(job))) throw Error('Unscheduled job');
if(mode!=='--preflight')collect(join(attempt,'audit'),job,{requireHost:true});
