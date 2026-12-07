import { readFile, writeFile } from 'node:fs/promises';
import { resolve, join, dirname } from 'node:path';
import { createHash } from 'node:crypto';
import { defaultPolicy, validatePolicy, policyId } from './policy.mjs';
import { evolve, selectCandidate, validateTrial, validateUsage } from './evolution.mjs';

/** A publication is verified before the run identity or any model is created. */
export async function loadPolicy(path, {allowSynthetic=false}={}) {
  const bytes=await readFile(resolve(path));
  const publication=JSON.parse(bytes);
  const policy=validatePolicy(publication.policy);
  if(publication.version!==1 || policyId(policy)!==publication.policyId
      || !publication.protocolId || typeof publication.review?.approved!=='boolean'
      || !Array.isArray(publication.validationRuns) || !publication.validationRuns.length)
    throw new Error('Invalid policy publication or policy hash');
  if(publication.synthetic && !allowSynthetic) throw new Error('Synthetic publication is not eligible for production');
  const state=JSON.parse(await readFile(join(dirname(resolve(path)),'checkpoint.json'),'utf8'));
  const digest=createHash('sha256').update(JSON.stringify(state.protocol)).digest('hex');
  if(state.status!=='complete'||state.inflight||state.protocolId!==digest||publication.protocolId!==digest
    || state.selectedPolicyId!==publication.policyId || publication.synthetic!==Boolean(state.protocol.synthetic))
    throw new Error('Publication checkpoint provenance mismatch');
  if(state.results.length!==state.protocol.validation.length*2
    ||new Set(state.results.map(r=>r.requestId)).size!==state.results.length
    ||new Set(state.results.map(r=>r.trial.runId)).size!==state.results.length)
    throw new Error('Invalid paired receipt identities');
  const accounted=[state.proposal,...state.results.map(r=>r.trial)].map(r=>validateUsage(r.usage))
    .reduce((sum,u)=>({tokens:sum.tokens+u.inputTokens+u.outputTokens+u.cacheReadTokens+u.cacheWriteTokens,cost:sum.cost+u.cost}),{tokens:0,cost:0});
  if(accounted.tokens>state.protocol.limits.maxTokens||accounted.cost>state.protocol.limits.maxCost)
    throw new Error('Publication exceeds learning budget');
  if(!publication.synthetic&&[...state.protocol.training,state.proposal,...state.results.map(r=>r.trial)].some(r=>r.synthetic===true))
    throw new Error('Synthetic receipts are ineligible for production');
  const pairs=state.protocol.validation.map((entry,pair)=>{
    const rows=state.results.filter(r=>r.pair===pair);
    if(rows.length!==2||new Set(rows.map(r=>r.arm)).size!==2)throw new Error('Incomplete paired receipts');
    return Object.fromEntries(rows.map(r=>[r.arm,validateTrial(r.trial,{taskId:entry.taskId,conditionsId:entry.conditionsId,split:'validation'})]));
  });
  const review=selectCandidate(state.protocol.parent,state.proposal.policy,pairs);
  const selected=review.approved?state.proposal.policy:state.protocol.parent;
  const references=state.results.map(r=>({requestId:r.requestId,runId:r.trial.runId,taskId:r.trial.taskId,policyId:r.trial.policyId}));
  if(policyId(selected)!==publication.policyId||JSON.stringify(review)!==JSON.stringify(publication.review)
    ||JSON.stringify(references)!==JSON.stringify(publication.validationRuns))throw new Error('Publication differs from paired evaluation');
  return {policy, policySource:{kind:'publication',path:resolve(path),policyId:publication.policyId,
    sha256:createHash('sha256').update(bytes).digest('hex'),protocolId:publication.protocolId,
    promoted:publication.review.approved,synthetic:publication.synthetic===true}};
}

/** Both library and CLI entry use this function; there is no silent default-policy fallback. */
export async function runConfigured(config,{policyPath,baseline=false,runner,allowSynthetic=false}={}) {
  if(Boolean(policyPath)===Boolean(baseline)) throw new Error('Choose exactly one policy publication or explicit baseline');
  const selected=policyPath?await loadPolicy(policyPath,{allowSynthetic}):{
    policy:defaultPolicy(),policySource:{kind:'baseline',policyId:policyId(defaultPolicy()),promoted:false}};
  const run=runner??(await import('./dsh.mjs')).runTask;
  return run({...config,...selected});
}

/** Executes the learning round, then routes held-out tasks through the frozen publication.
 * The driver owns metered model/evaluator calls and receives remaining learning limits.
 * A journal intent prevents a crashed test attempt being dispatched a second time.
 */
export async function runCampaign(options) {
  const {tests=[],run,allowSynthetic=false,testLimits}=options;
  const ids=new Set(options.testIds??[]);
  if(tests.some(t=>!ids.has(t.taskId)) || new Set(tests.map(t=>t.taskId)).size!==tests.length)
    throw new Error('Test runs must match unique held-out IDs');
  if(tests.length && typeof run!=='function') throw new Error('A metered test runner is required');
  if(tests.length&&(!Number.isSafeInteger(testLimits?.maxTokens)||testLimits.maxTokens<=0
    ||!Number.isFinite(testLimits?.maxCost)||testLimits.maxCost<=0))throw new Error('Finite total testLimits required');
  const publication=await evolve(options);
  const path=join(resolve(options.out),'selected.json');
  const selected=await loadPolicy(path,{allowSynthetic});
  const plan=JSON.stringify({tests,testLimits,policyId:publication.policyId});
  const planPath=join(resolve(options.out),'test-plan.json');
  try{await writeFile(planPath,plan,{flag:'wx'});}catch(error){
    if(error.code!=='EEXIST')throw error;
    if(await readFile(planPath,'utf8')!==plan)throw new Error('Frozen test plan mismatch');
  }
  const results=[];
  let tokens=0,cost=0;
  function account(result,task){
    if(result.controller?.policyId!==publication.policyId||result.campaign?.taskId!==task.taskId
      ||result.campaign?.policyId!==publication.policyId)throw new Error('Test receipt identity mismatch');
    let usage=result.usage;
    if(Array.isArray(usage?.records)){
      if(usage.unknown||usage.records.some(r=>r.status!=='settled'))throw new Error('Unsettled test usage; intent retained');
      usage=usage.records.reduce((sum,r)=>{
        for(const k of ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens'])sum[k]+=r.usage?.[k]??0;
        return sum;
      },{inputTokens:0,outputTokens:0,cacheReadTokens:0,cacheWriteTokens:0,cost:(usage.accountedMicroCny??NaN)/1000000});
    }
    const u=validateUsage(usage);tokens+=u.inputTokens+u.outputTokens+u.cacheReadTokens+u.cacheWriteTokens;cost+=u.cost;
    if(tokens>testLimits.maxTokens||cost>testLimits.maxCost)throw new Error('Test runner exceeded remaining budget');
  }
  for(const task of tests) {
    const id=createHash('sha256').update(task.taskId).digest('hex');
    const receipt=join(resolve(options.out),`test-${id}.json`);
    try { const saved=JSON.parse(await readFile(receipt,'utf8'));account(saved,task);results.push(saved); continue; }
    catch(error) { if(error.code!=='ENOENT')throw error; }
    const intent=join(resolve(options.out),`test-${id}.intent.json`);
    const budget={maxTokens:testLimits.maxTokens-tokens,maxCost:testLimits.maxCost-cost};
    if(budget.maxTokens<=0||budget.maxCost<=0)throw new Error('Total test budget exhausted');
    await writeFile(intent,JSON.stringify({taskId:task.taskId,policyId:publication.policyId}),{flag:'wx'});
    const result={...await run({...task,...selected,budget}),campaign:{taskId:task.taskId,policyId:publication.policyId}};
    if(result.controller?.policyId!==publication.policyId)throw new Error('Test runner did not activate selected policy');
    await writeFile(receipt,JSON.stringify(result,null,2),{flag:'wx'});
    account(result,task);
    results.push(result);
  }
  return {publication,results,testUsage:{tokens,cost}};
}
