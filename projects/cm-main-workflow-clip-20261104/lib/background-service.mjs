import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {validateBackgroundConfig} from './background.mjs';

const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const read=file=>JSON.parse(fs.readFileSync(file,'utf8'));
const alive=pid=>{if(!Number.isSafeInteger(pid)||pid<=0)return false;try{process.kill(pid,0);return true;}catch(e){return e.code==='EPERM';}};
const sleep=ms=>new Promise(resolve=>setTimeout(resolve,ms));
export function backgroundStatus(file) {
  const config=validateBackgroundConfig(read(file));
  const optional=name=>{const p=path.join(config.workspace,name);return fs.existsSync(p)?read(p):null;};
  const lock=optional('.worker.lock');
  const state=optional('background-state.json');
  const limits={budget_cny:config.budget_cny,max_jobs:config.max_jobs,
    remaining_cny:state?Math.max(0,config.budget_cny-state.spent_cny-state.reserved_cny):config.budget_cny,
    registered_jobs:Object.keys(state?.jobs??{}).length};
  return {config:path.resolve(file),workspace:config.workspace,
    running:!!lock&&lock.hostname===os.hostname()&&alive(lock.pid),lock,
    ready:optional('worker-ready.json'),stop_requested:fs.existsSync(path.join(config.workspace,'stop-request.json')),
    limits,state};
}
export function stopBackground(file) {
  const config=validateBackgroundConfig(read(file));fs.mkdirSync(config.workspace,{recursive:true});
  const marker=path.join(config.workspace,'stop-request.json');
  if(!fs.existsSync(marker))fs.writeFileSync(marker,JSON.stringify({requested:new Date().toISOString(),reason:'operator_stop'})+'\n',{flag:'wx'});
  return {stop_requested:true,workspace:config.workspace,behavior:'current arm settles; no new arm starts'};
}
export async function startBackground(file) {
  const filename=path.resolve(file),config=validateBackgroundConfig(read(filename));
  fs.mkdirSync(config.workspace,{recursive:true});
  const status=backgroundStatus(filename);
  if(status.running)return {...status,already_running:true};
  if(status.lock&&status.lock.hostname!==os.hostname())throw Error('worker lock belongs to another host; start on that host');
  // A requested restart is the only operation that clears a prior cooperative stop.
  for(const name of ['stop-request.json','worker-ready.json']) {
    const p=path.join(config.workspace,name);if(fs.existsSync(p))fs.unlinkSync(p);
  }
  const out=fs.openSync(path.join(config.workspace,'daemon.stdout.log'),'a');
  const err=fs.openSync(path.join(config.workspace,'daemon.stderr.log'),'a');
  let child;
  try{child=spawn(process.execPath,[path.join(root,'background.mjs'),'--config',filename],{
    cwd:root,detached:true,windowsHide:true,shell:false,stdio:['ignore',out,err]});}
  finally{fs.closeSync(out);fs.closeSync(err);}
  let failure=null,exited=false;
  child.on('error',error=>{failure=error;});child.on('exit',()=>{exited=true;});child.unref();
  for(let n=0;n<100;n++) {
    if(failure)throw failure;
    const value=backgroundStatus(filename);
    if(value.ready?.pid===child.pid&&value.running)return {...value,started:true};
    if(exited)throw Error('background startup failed; inspect daemon.stderr.log');
    await sleep(100);
  }
  throw Error('background readiness timeout; inspect status before restarting');
}
