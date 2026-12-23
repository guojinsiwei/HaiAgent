import {readFileSync,writeFileSync,realpathSync,existsSync} from 'node:fs';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {digest} from '../src/policy.mjs';
import {workerId} from '../evolution/protocol.mjs';
import {registerTransport,route} from './transport.mjs';
import profile from '../profiles/tb2-gpt.json' with {type:'json'};
const hash=u=>createHash('sha256').update(readFileSync(new URL(u,import.meta.url))).digest('hex');
export async function installSolver(ctx,{job,directory,workspace,taskInstructionPath,evoPolicy,key,budget,ingress,proxy}) {
  const {experiment,task,arm,policyId,source}=job;
  const files=JSON.parse(readFileSync(new URL('./rfiles/source.json',import.meta.url)));
  const root={appworld:'/app',tb21:'/app',longcli:'/app',sweverified:'/testbed',swepro:'/app'}[job.benchmark];
  const wall=job.benchmark==='swepro'?3000:7200;
  if(Object.keys(files).length!==15||digest(files)!==job.pluginLock||files['recuris-dsh/src/plugin.mjs']!==source||
     source!=='64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9'||
     !Object.entries(files).every(([name,id])=>hash('./rfiles/'+name)===id)||
     arm!=='parent'||job.split!=='validation'||workerId!==job.workerId||job.id!==digest([experiment,task,arm])||
     process.env.EVO_DOMAIN!==job.benchmark||!task.startsWith(job.benchmark+':')||
     process.env.DELTA2_TASK_ID!==task||process.env.DELTA2_VALIDATION_ID!==experiment||
     process.env.KZ_APPWORLD!==(job.benchmark==='appworld'?'1':'0')||!(/^[0-9a-f]{64}$/).test(experiment)||
     realpathSync(workspace)!==root||realpathSync(directory)!=='/audit'||taskInstructionPath!=='EVO_TASK.md'||
     route.model!=='gpt-6.2-sol'||route.reasoningEffort!=='low'||profile.costPolicy.model!==route.model||
     profile.maxRequests!==400||profile.maxTools!==600||profile.wallSeconds!==7200||profile.costPolicy.limitCny!==50||
     digest(JSON.parse(readFileSync(evoPolicy)))!==policyId||digest({workflow:null})!==policyId||
     ['recuris','kz','run.json','official.json'].some(n=>existsSync(path.join(directory,n))))
    throw Error('Recuris environment or source mismatch');
  const plugin=await import('./rfiles/recuris-dsh/src/plugin.mjs');
  if(!plugin.inject.every(x=>ctx.get(x)))throw Error('Missing native services');
  await ctx.plugin({name:'delta2-evo-transport',inject:['llm','tools'],apply(host){
    registerTransport(host,{directory,experiment,task,arm,key,budget,ingress,proxy,firstRole:'recuris_initialize'});
  }});
  const check={apiRequests:400,tools:600,wallSeconds:wall};
  const config={workspace,auditDir:path.join(directory,'recuris'),python:'/opt/kz-python/bin/python3',
    route,offline:false,crossTaskMemory:false};
  // Client and host enforce the same solving time. Only exclude locally observed admission waits.
  const limits={...check};
  Object.defineProperty(limits,'wallSeconds',{enumerable:true,get(){
    const f=path.join(directory,'local-admission.jsonl');
    if(!existsSync(f))return wall;
    return wall+readFileSync(f,'utf8').split('\n').filter(Boolean).reduce((t,line)=>t+JSON.parse(line).wait_ms,0)/1000;
  }});
  await ctx.plugin(plugin,{...config,budget:limits,instruction:readFileSync(taskInstructionPath,'utf8')});
  writeFileSync(path.join(directory,'pair-identity.json'),JSON.stringify({
    experiment,task,arm,source,workerId,policyId,policy:job.policy,sourceCount:15,files,route,
    config:{...config,budget:check},method:'recuris',pluginLock:job.pluginLock,
    loader:hash('./pair-loader.mjs'),transport:hash('./transport.mjs'),guard:hash('../infra/pair-responses.mjs'),
    stream:hash('../infra/pair-stream.mjs')
  }),{flag:'wx'});
  return route;
}
