import {readFileSync,existsSync,mkdirSync,writeFileSync,renameSync} from 'node:fs';
import {join,resolve} from 'node:path';
import {digest} from '../src/policy.mjs';
import {schedule} from './study.mjs';
import {advance} from './loop.mjs';
import {collect} from './receipts.mjs';

const [manifest,output]=process.argv.slice(2);
if(!manifest || !output) throw Error('Usage: node evolution/cli.mjs manifest.json study-directory');
const root=resolve(output);
mkdirSync(root,{recursive:true});
for(const folder of ['policies','results'])mkdirSync(join(root,folder),{recursive:true});
const json=x=>JSON.stringify(x,null,2)+'\n';
function pin(name,data) {
  const file=join(root,name);
  if(existsSync(file)) {
    if(readFileSync(file,'utf8')!==json(data))throw Error('Changed study artifact '+name);
  } else writeFileSync(file,json(data),{flag:'wx'});
}
function refresh(name,data) {
  const file=join(root,name);
  writeFileSync(file+'.tmp',json(data));
  renameSync(file+'.tmp',file);
}
const plan=schedule(JSON.parse(readFileSync(manifest,'utf8')));
pin('plan.json',plan);
// A job is pending until its trusted host writes run.json last. Existing
// receipts cannot be replaced to obtain a more favorable result.
const report=advance(plan,job=>{
  const dir=join(root,'results',job.id);
  const lock=join('results',job.id,'observed.json');
  if(!existsSync(join(dir,'run.json'))) {
    if(existsSync(join(root,lock)))throw Error('Lost completed job '+job.id);
    return null;
  }
  const row=collect(dir,job,{requireHost:true});
  pin(lock,{id:job.id,hash:digest(row)});
  return row;
},{firstRoundOnly:existsSync(join(root,'FIRST_ROUND_ONLY'))});
const {jobs=[],...progress}=report;
for(const job of jobs)pin(join('policies',job.policyId+'.json'),job.policy);
if(report.policy)pin('final-policy.json',report.policy);
refresh('report.json',progress);
refresh('pending.json',jobs);
console.log(JSON.stringify({status:report.status,round:jobs[0]?.round,
  complete:report.summary.length,pending:jobs.length,policy:report.policy && digest(report.policy)}));
