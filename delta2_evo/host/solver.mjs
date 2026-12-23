// One trusted DSH worker and one fresh audit directory per trial.
import {openAIResponsesApi} from '@earendil-works/pi-ai/api/openai-responses.lazy';
import {realpathSync,existsSync} from 'node:fs';
import path from 'node:path';
import {PiAiAdapter} from '@deepseek-ai/dsh-llm-pi-ai';
import * as delta from '../src/plugin.mjs';
import {loadPolicy} from '../src/exploration-policy.mjs';
import {digest} from '../src/policy.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';
import {workerId} from '../evolution/protocol.mjs';
import profile from '../profiles/tb2-gpt.json' with {type:'json'};
import {createResponsesGuard,endpoint,model,gptRequestScope} from '../infra/responses.mjs';

// Use the host protocol's per-call transport, never patch global fetch.
const {provider,maxInputTokens:contextWindow,maxOutputTokens:maxTokens}=profile.costPolicy;
export const route=Object.freeze({provider,model,maxTokens,reasoningEffort:'low'});
// The guard buffers until validation and settlement. Only its byte watchdog
// can measure network inactivity. Keep both outer waits within the task wall,
// which is independently enforced from solver start by the host.
const deliveryTimeoutMs=profile.wallSeconds*1000;

// The headless benchmark has no approval channel. Do not advertise optional
// escalation arguments that can never succeed there. Leave the registry,
// execution-time validation and every returned tool argument untouched.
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

function adapterFor(guard,key) {
  const api=openAIResponsesApi(), baseUrl=endpoint.slice(0,-'/responses'.length);
  const entry={id:model,name:model,api:'openai-responses',provider,baseUrl,input:['text'],
    contextWindow,maxTokens,reasoning:true,thinkingLevelMap:{low:'low'},
    cost:{input:0,output:0,cacheRead:0,cacheWrite:0}};
  // The SDK gets only a placeholder. The host credential enters at the
  // guarded proxy boundary, never in a child environment or in model options.
  const guardedFetch=(url,init)=>{
    const headers=new Headers(init.headers);
    headers.set('authorization','Bearer '+key);
    return guard(url,{...init,headers});
  };
  // pi-ai can reconstruct tools from the transcript. Filter the final payload.
  const stream=method=>(spec,context,options)=>api[method](spec,context,
    {...options,fetch:guardedFetch,maxRetries:0,timeoutMs:deliveryTimeoutMs,
      onPayload:async(payload,spec)=>headlessTools(await options?.onPayload?.(payload,spec)??payload)});
  const piProvider={id:provider,name:provider,baseUrl,getModels:()=>[entry],
    auth:{apiKey:{name:provider,resolve:async()=>({auth:{},source:provider})}},
    stream:stream('stream'),streamSimple:stream('streamSimple')};
  const profiles=new Map([[provider,{provider,piProvider,reasoning:'low',
    streamIdleTimeoutMs:deliveryTimeoutMs,modelErrors:new Map(),configuredMaxTokens:new Map([[model,maxTokens]])}]]);
  return new PiAiAdapter({profiles:()=>profiles,resolveApiKey:async()=>'guarded-local-route'});
}

function registerTransport(ctx,config) {
  const guard=createResponsesGuard({...config,maxRequests:profile.maxRequests});
  ctx.llm.registerAdapter([provider],adapterFor(guard,config.key));
  ctx.on('agent/request',async(_,next)=>({...await next(),...route}));
  let number=0,tools=0;
  ctx.on('tools/execute',async(_,next)=>{
    if (++tools>profile.maxTools) throw Error('Shared tool limit exceeded');
    return next();
  });
  ctx.on('llm/stream',async function*(options,next){
    if (options.provider!==provider || options.model!==model)
      throw Error('Unregistered Delta2-Evo model route');
    const role=options.sessionId?.includes(':kz:')?options.sessionId.split(':').at(-2):options.purpose??'solver';
    const scope={role,number:++number};
    const iterator=gptRequestScope.run(scope,()=>next()[Symbol.asyncIterator]());
    try {
      while (true) {
        const part=await gptRequestScope.run(scope,()=>iterator.next());
        if (part.done) return;
        yield part.value;
      }
    } finally { await gptRequestScope.run(scope,()=>iterator.return?.()); }
  });
}

export async function installSolver(ctx,{job,directory,workspace,taskInstructionPath,evoPolicy,key,budget,ingress,proxy}) {
  const {experiment,task,arm,benchmark,policyId}=job;
  if (!delta.inject.every(name=>ctx.get(name))) throw Error('Missing native DSH host services');
  if (process.env.HLD_PLANNER_PROTOCOL!=='3' || process.env.DELTA2_TASK_ID!==task ||
      process.env.DELTA2_VALIDATION_ID!==experiment || !/^[a-f0-9]{64}$/.test(experiment) ||
      !['appworld','swegym'].includes(benchmark) || !task.startsWith(benchmark+':') ||
      (process.env.KZ_APPWORLD==='1')!==(benchmark==='appworld') ||
      job.id!==digest([experiment,task,arm]) || job.source!==workflowSourceIdentity().sourceHash || job.workerId!==workerId ||
      (arm!=='parent' && arm!==policyId)) throw Error('Mismatched experiment, worker or source');
  if (![directory,workspace,evoPolicy].every(p=>typeof p==='string' && path.isAbsolute(p)) ||
      !taskInstructionPath) throw Error('Missing absolute worker paths or public instruction');
  const root=realpathSync(workspace), logs=realpathSync(directory);
  const rel=path.relative(root,logs);
  if ((!path.isAbsolute(rel) && rel!=='..' && !rel.startsWith('..'+path.sep)) ||
      ['kz','official.json','run.json'].some(name=>existsSync(path.join(logs,name))))
    throw Error('Expected fresh logs outside the workspace');
  if (digest(job.policy)!==policyId || digest(loadPolicy(evoPolicy,root))!==policyId)
    throw Error('Exploration policy mismatch');
  if (profile.costPolicy.model!==model) throw Error('Inconsistent model profile');
  await ctx.plugin({name:'delta2-evo-transport',inject:['llm','tools'],apply(host){
    registerTransport(host,{directory:logs,experiment,task,arm,key,budget,ingress,proxy});
  }});
  await ctx.plugin(delta,{...profile,workspace:root,taskInstructionPath,auditDir:path.join(logs,'kz'),
    enabled:true,full:true,monitorEnabled:false,criticEnabled:true,
    semanticPlannerEnabled:true,explorationEnabled:true,evoPolicy});
  return route;
}
