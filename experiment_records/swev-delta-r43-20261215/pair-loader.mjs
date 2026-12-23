// Adapter only. Read-only plugin sources are checked, then imported from the selected tree.
import {createHash} from 'node:crypto';
import {existsSync, readFileSync, readdirSync, realpathSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {digest} from '../src/policy.mjs';
import {workerId} from '../evolution/protocol.mjs';
import {registerTransport,route} from './transport.mjs';
import profile from '../profiles/tb2-gpt.json' with {type:'json'};

const root=new URL('../src/',import.meta.url);
const hash=file=>createHash('sha256').update(readFileSync(file)).digest('hex');

// Delta already supports a read-only DSH sandbox provider. Give it the same
// read-only isolated container and writable, disposable /tmp as R4.3.
const sandbox={
  async confine(argv,options,signal) {
    signal?.throwIfAborted();
    if(options.mode!=='read-only'||options.workspaceRoot!=='/testbed'||argv.length!==5||
       argv.slice(0,-1).join(' ')!=='/bin/bash --noprofile --norc -c')
      throw Error('Unexpected read-only review scope');
    // The execution working directory comes from the native DSH tool args.
    const client=path.join(path.dirname(new URL(import.meta.url).pathname),'review-client.mjs');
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
export async function installSolver(ctx,{job,directory,workspace,taskInstructionPath,evoPolicy,key,budget,ingress,proxy}) {
  const {experiment,task,arm,policyId}=job;
  const frozen=arm==='delta';
  const src=readdirSync(root).filter(x=>x.endsWith('.mjs')).sort().map(x=>[x,hash(new URL(x,root))]);
  const source=digest(frozen?Object.fromEntries(src):src);
  const expected=frozen?'5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6':'b96aafad045c2c2ae5173e6f2e78eba7503620e9c24b4d0e3f51e58d292a3f64';
  if(!['delta','r43'].includes(arm)||!task.startsWith('sweverified:')||job.benchmark!=='sweverified'||
     source!==expected||src.length!==(frozen?44:56)||job.source!==source||
     process.env.HLD_PLANNER_PROTOCOL!=='3'||process.env.DELTA2_TASK_ID!==task||
     process.env.DELTA2_VALIDATION_ID!==experiment||!(/^[a-f0-9]{64}$/).test(experiment)||
     process.env.KZ_APPWORLD!=='0'||process.env.DELTA2_REVIEW!=='isolated'||
     job.id!==digest([experiment,task,arm])||job.workerId!==workerId||
     route.model!=='gpt-6.2-sol'||route.reasoningEffort!=='low'||profile.costPolicy.model!==route.model||
     profile.maxRequests!==400||profile.maxTools!==600||profile.wallSeconds!==7200||profile.costPolicy.limitCny!==50)
    throw Error('SWE Verified arm, source, task or budget mismatch');
  if(realpathSync(workspace)!=='/testbed'||realpathSync(directory)!=='/audit'||
     taskInstructionPath!=='EVO_TASK.md'||evoPolicy!=='/run/evo/policy.json'||
     ['kz','official.json','run.json'].some(n=>existsSync(path.join(directory,n))))
    throw Error('Expected a fresh SWE Verified workspace');
  const plugin=await import('../src/plugin.mjs');
  if(!plugin.inject.every(name=>ctx.get(name)))throw Error('Missing native DSH host services');
  const policy=JSON.parse(readFileSync(evoPolicy));
  if(digest(policy)!==policyId||digest(job.policy)!==policyId||
     policyId!=='599604859c1002a82e435855971b2f4f3c5aafd7e3c27f298fa59ab2b24cd12f')
    throw Error('Invalid policy');
  if(!frozen) {
    const {loadPolicy}=await import('../src/exploration-policy.mjs');
    if(digest(loadPolicy(evoPolicy,workspace))!==policyId)throw Error('Invalid R4.3 seed');
  }
  const roles={enabled:true,full:true,monitorEnabled:frozen,criticEnabled:true,
               semanticPlannerEnabled:true,explorationEnabled:true};
  const config={...profile,workspace,taskInstructionPath,auditDir:path.join(directory,'kz'),...roles,
    ...(frozen?{backtracking:false,localCorrection:true,reconnaissanceEnabled:true,
        semanticReconnaissanceSteps:3,semanticRouteWindow:12,semanticPlannerCooldown:4,semanticMaxRoutes:12,
        explorationMaxExecutions:8,explorationRejectLimit:2,explorationCooldownSteps:4,
        fullContextChars:24000,memoryReserveChars:8000,monitorCooldown:8,repeatedFailureThreshold:3,
        diagnosticAdvisorThreshold:14,maxAdvisorCalls:6,advisorCooldownTools:5}: {evoPolicy})};
  await ctx.plugin({name:'delta2-evo-transport',inject:['llm','tools'],apply(host){
    registerTransport(host,{directory,experiment,task,arm,key,budget,ingress,proxy});
  }});
  await ctx.plugin(frozen?withReviewer(plugin):plugin,config);
  writeFileSync(path.join(directory,'pair-identity.json'),JSON.stringify({
    experiment,task,arm,source,workerId,roleConfig:roles,plannerProtocol:3,policyId:frozen?null:policyId,
    policy:frozen?null:policy,
    sourceCount:src.length,files:Object.fromEntries(src),route,config,reviewer:'isolated',
    loader:hash(new URL(import.meta.url)),transport:hash(new URL('./transport.mjs',import.meta.url)),
    guard:hash(new URL('../infra/pair-responses.mjs',import.meta.url))
  }),{flag:'wx'});
  return route;
}
