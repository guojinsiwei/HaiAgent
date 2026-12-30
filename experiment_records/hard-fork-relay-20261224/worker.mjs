// Native DSH TB2.1 fork worker. All API requests cross the host gate, including
// auxiliary roles. The archived shell transcript is data only, never executed.
import {condition,variants,temperature} from './conditions.mjs';
import {AsyncLocalStorage} from 'node:async_hooks';
import http from 'node:http';
import {openAICompletionsApi} from '@earendil-works/pi-ai/api/openai-completions.lazy';
import {PiAiAdapter} from '@deepseek-ai/dsh-llm-pi-ai';
import {createHash} from 'node:crypto';
import {readFileSync,readdirSync,writeFileSync,appendFileSync} from 'node:fs';
import path from 'node:path';
export const name='evo-runner',inject=['llm','tools','systemPrompt'];
const {job,profile,worker}=JSON.parse(readFileSync('/run/evo/config.json'));
const {provider,model,maxInputTokens:contextWindow,maxOutputTokens:maxTokens}=profile.route;
if(profile.costPolicy!=null||profile.maxRequests!==400||profile.maxTools!==600||profile.wallSeconds!==7200)
  throw Error('wrong limits');
const route={provider,model,maxTokens},scope=new AsyncLocalStorage();
const sha=v=>createHash('sha256').update(v).digest('hex');
const baseUrl='https://relay.example.invalid/v1';
const directory='/audit', workspace=process.cwd();
const DELTA='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea';
const {point,goal,original,memoryLock,memory}=JSON.parse(readFileSync('/run/evo/condition.json'));
const {plugin:history,transcript}=condition(point,goal,original,job.arm,memoryLock,memory);
let seenSolver=false;

// Validate the actual translated request before it can leave the container.
function verifyInitial(messages,tools) {
  const texts=messages.flatMap(m=>Array.isArray(m.content)?m.content.map(c=>c.text??''):[m.content??'']);
  const names=tools.map(t=>t.function?.name);
  const check={
    goal:texts.some(t=>t.includes(goal.trim())),
    transcript:texts.reduce((n,t)=>n+t.split(transcript).length-1,0),
    memory:memory ? texts.reduce((n,t)=>n+t.split(memory).length-1,0) : 0,
    tools:names
  };
  writeFileSync('/audit/initial-input.json',JSON.stringify(check),{flag:'wx'});
  if(!check.goal||check.transcript!==1||check.memory!==(job.arm==='rb'?1:0)||
      !names.includes('bash')||names.includes('kz_strategy')!==(job.arm==='delta_v4')||
      (job.arm!=='delta_v4'&&names.some(t=>t?.startsWith('kz_'))))
    throw Error('DSH initial condition mismatch');
  seenSolver=true;
}
export function headlessTools(context,env=process.env) {
  if(env.DSH_APPROVAL_POLICY!=='never'||env.DSH_PERMISSION_MODE!=='danger-full-access'||
     !Array.isArray(context.tools))return context;
  return {...context,tools:context.tools.map(tool=>{
    const schema=tool.parameters;
    const props=schema?.properties;
    if(!['bash','edit','write'].includes(tool.name)||!props?.sandbox_permissions||!props.justification||
       schema.required?.some(k=>k==='sandbox_permissions'||k==='justification'))return tool;
    const {sandbox_permissions,justification,...properties}=props;
    return {...tool,parameters:{...schema,properties}};
  })};
}


const sandbox={
  async confine(argv,options,signal) {
    signal?.throwIfAborted();
    if(options.mode!=='read-only'||options.workspaceRoot!==({appworld:'/app',tb21:'/app',longcli:'/app',sweverified:'/testbed',swepro:'/app'})[process.env.EVO_DOMAIN]||argv.length!==5||
       argv.slice(0,-1).join(' ')!=='/bin/bash --noprofile --norc -c')
      throw Error('Unexpected read-only review scope');
    // The execution working directory comes from the native DSH tool args.
    const client='/opt/delta2_evo/host/review-client.mjs';
    const encode="process.argv[2]=Buffer.from(JSON.stringify({cmd:Buffer.from(process.argv[1],'base64url').toString(),cwd:process.cwd()})).toString('base64url');await import("+JSON.stringify(client)+")";
    return {enforcement:'full',argv:[process.execPath,'--input-type=module','-e',encode,'--',Buffer.from(argv[4]).toString('base64url')]};
  }
};
function withReviewer(plugin) {
  return {name:plugin.name,inject:plugin.inject,apply(host,opts){
    return plugin.apply(new Proxy(host,{get(target,key){
      if(key==='get')return (name,...args)=>name==='sandbox'?sandbox:target.get(name,...args);
      return Reflect.get(target,key,target);
    }}),opts);
  }};
}

function send(body,signal) {
  return new Promise((resolve,reject)=>{
    const q=http.request({socketPath:'/run/evo/gate.sock',path:'/model',method:'POST',signal,
      headers:{'content-length':Buffer.byteLength(body)}},res=>{
      let data='';
      res.setEncoding('utf8'); res.on('data',v=>data+=v);
      res.on('error',reject); res.on('end',()=>{
        if(res.statusCode!==200)return reject(Error('gate '+res.statusCode+' '+data.slice(0,200)));
        try{resolve(JSON.parse(data))}catch(e){reject(e)}
      });
    });
    q.on('error',reject); q.end(body);
  });
}
async function guardedFetch(url,init) {
  const info=scope.getStore(),body=JSON.parse(init.body);
  if(!info||body.model!==model||String(url)!==baseUrl+'/chat/completions')throw Error('unexpected DSH request');
  const messages=body.messages.map(m=>m.role==='developer'?{...m,role:'system'}:m);
  if(!seenSolver&&['solver','agent','main','chat','default','completion'].includes(info.role))
    verifyInitial(messages,body.tools??[]);
  const r=await send(JSON.stringify({...info,messages,tools:body.tools??[],max_tokens:Math.min(body.max_tokens??maxTokens,maxTokens)}),init.signal);
  if(r.model!==model)throw Error('unexpected gate model');
  const common={id:r.id,object:'chat.completion.chunk',created:Math.floor(Date.now()/1000),model:r.model};
  const delta={role:'assistant',content:r.content};
  if(r.calls.length) delta.tool_calls=r.calls.map((call,index)=>({...call,index}));
  const chunk=v=>'data: '+JSON.stringify({...common,...v})+'\n\n';
  const data=chunk({choices:[{index:0,delta,finish_reason:null}]})+
    chunk({choices:[{index:0,delta:{},finish_reason:r.calls.length?'tool_calls':'stop'}],usage:r.usage})+'data: [DONE]\n\n';
  return new Response(data,{headers:{'content-type':'text/event-stream'}});
}
function adapter(){
  const api=openAICompletionsApi(),timeoutMs=profile.wallSeconds*1000;
  const entry={id:model,name:model,api:'openai-completions',provider,baseUrl,input:['text'],contextWindow,maxTokens,reasoning:false,
    compat:{supportsDeveloperRole:false,supportsStore:false,supportsReasoningEffort:false,maxTokensField:'max_tokens',supportsUsageInStreaming:true},
    cost:{input:0,output:0,cacheRead:0,cacheWrite:0}};
  const stream=method=>(spec,context,options)=>api[method](spec,headlessTools(context),
    {...options,fetch:guardedFetch,maxRetries:0,timeoutMs});
  const piProvider={id:provider,name:provider,baseUrl,getModels:()=>[entry],
    auth:{apiKey:{name:provider,resolve:async()=>({auth:{},source:provider})}},
    stream:stream('stream'),streamSimple:stream('streamSimple')};
  const profiles=new Map([[provider,{provider,piProvider,streamIdleTimeoutMs:timeoutMs,modelErrors:new Map(),
    configuredMaxTokens:new Map([[model,maxTokens]])}]]);
  return new PiAiAdapter({profiles:()=>profiles,resolveApiKey:async()=>'local-only'});
}
function install(ctx){
  ctx.llm.registerAdapter([provider],adapter());
  ctx.on('agent/request',async(_,next)=>({...await next(),...route}));
  let number=0,tools=0;
  ctx.on('tools/execute',async(arg,next)=>{
    if(tools>=profile.maxTools) {
      appendFileSync('/audit/blocked-tools.jsonl',JSON.stringify({tools,at:Date.now()})+'\n');
      throw Error('Shared tool limit exceeded');
    }
    appendFileSync('/audit/tools.jsonl',JSON.stringify({n:++tools,time:Date.now(),tool:arg?.name??arg?.toolName??arg?.tool?.name})+'\n');
    return next();
  });
  ctx.on('llm/stream',async function*(options,next){
    if(options.provider!==provider||options.model!==model) throw Error('invalid provider');
    const role=options.sessionId?.includes(':kz:')?options.sessionId.split(':').at(-2):options.purpose??'solver';
    const info={role,number:++number};
    const iterator=scope.run(info,()=>next()[Symbol.asyncIterator]());
    try{while(true){
      const part=await scope.run(info,()=>iterator.next());
      if(part.done)return;
      yield part.value;
    }}finally{await scope.run(info,()=>iterator.return?.())}
  });
}
export async function apply(ctx){
  const {task,arm,experiment}=job;
  if(!variants.includes(arm)||model!=='deepseek-v4.1-flash-1214'||provider!=='relaycore-deepseek'||
    task!==point.task||!['tb21','appworld','longcli'].includes(job.benchmark)||workspace!=='/app'||
    process.env.DELTA2_TASK_ID!==task||process.env.DELTA2_VALIDATION_ID!==experiment||
    process.env.HLD_PLANNER_PROTOCOL!=='3'||process.env.EVO_DOMAIN!==job.benchmark||
    (process.env.KZ_APPWORLD==='1')!==(job.benchmark==='appworld')||workspace!==job.workspace||
    sha(readFileSync(new URL(import.meta.url)))!==worker)throw Error('worker identity');
  await ctx.plugin({name:'shared-transport',inject:['llm','tools'],apply:install});
  await ctx.plugin(history);
  const identity={arm,experiment,task,route,profile,worker,point:point.id,goal:sha(goal),
    observations:sha(transcript),memory:memory?sha(memory):null,prefix:sha(original),
    solverTemperature:temperature(arm,'solver'),samples:1,conditions:sha(readFileSync(new URL('./conditions.mjs',import.meta.url))),
    dsh:JSON.parse(readFileSync('/opt/node_modules/@deepseek-ai/dsh/package.json')).version};
  if(identity.dsh!=='0.2.0-rc.2')throw Error('DSH version drift');
  if(arm==='delta_v4'){
    const root=new URL('../src/',import.meta.url),policy={workflow:null};
    const files=Object.fromEntries(readdirSync(root).filter(n=>n.endsWith('.mjs')).sort().map(n=>[n,sha(readFileSync(new URL(n,root)))]));
    const source=sha(JSON.stringify(files));
    if(source!==DELTA||source!==job.source||Object.keys(files).length!==45)throw Error('Delta v4 drift '+source);
    const plugin=await import('../src/plugin.mjs');
    if(!plugin.inject.every(n=>ctx.get(n)))throw Error('missing DSH services');
  const roles={enabled:true,full:true,monitorEnabled:true,criticEnabled:true,
               semanticPlannerEnabled:true,explorationEnabled:true};
  const {route:transport,...limits}=profile;
  const config={...limits,costPolicy:null,budgetDisabled:false,trainingPolicy:policy,workspace,auditDir:path.join(directory,'kz'),...roles,
    backtracking:false,localCorrection:true,reconnaissanceEnabled:true,
        semanticReconnaissanceSteps:3,semanticRouteWindow:12,semanticPlannerCooldown:4,semanticMaxRoutes:12,
        explorationMaxExecutions:8,explorationRejectLimit:2,explorationCooldownSteps:4,
        fullContextChars:24000,memoryReserveChars:8000,monitorCooldown:8,repeatedFailureThreshold:3,
        diagnosticAdvisorThreshold:14,maxAdvisorCalls:6,advisorCooldownTools:5};

    await ctx.plugin(withReviewer(plugin),config);
    Object.assign(identity,{source,config});
  }
  writeFileSync('/audit/identity.json',JSON.stringify(identity),{flag:'wx'});
}
