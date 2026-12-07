import test from 'node:test';
import assert from 'node:assert/strict';
import {mkdtemp,readFile,writeFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {defaultPolicy,policyId} from '../src/policy.mjs';
import {runCampaign,runConfigured,loadPolicy} from '../src/campaign.mjs';
import {selectCandidate,validateUsage} from '../src/evolution.mjs';

function receipt(policy,id,split,tokens){return {runId:`${id}-${policyId(policy)}`,taskId:id,split,
 policyId:policyId(policy),conditionsId:'synthetic-fixture',complete:true,cleaned:true,activated:true,
 status:'submitted',score:1,officialSuccess:true,usage:{inputTokens:10,outputTokens:10,cacheReadTokens:tokens,cost:0}};}
test('learning publishes and held-out run actually activates publication, resume spends nothing',async t=>{
 const out=await mkdtemp(join(tmpdir(),'t-hld-campaign-'));t.after(()=>rm(out,{recursive:true,force:true}));
 const parent=defaultPolicy(),candidate=defaultPolicy();candidate.filter.maxChars=2000;let runs=0;
 const options={out,parent,synthetic:true,allowSynthetic:true,training:[receipt(parent,'train','train',100)],
 validation:[{taskId:'validate',conditionsId:'synthetic-fixture'}],testIds:['held'],tests:[{taskId:'held'}],
 limits:{maxTokens:10000,maxCost:1},testLimits:{maxTokens:100,maxCost:1},propose:async()=>({policy:candidate,hypothesis:'Compact bounded previews.',usage:{inputTokens:1,outputTokens:1,cost:0}}),
 evaluate:async({policy,taskId,split})=>receipt(policy,taskId,split,policyId(policy)===policyId(parent)?100:50),
 run:async({policy,policySource,budget})=>{runs++;assert.equal(budget.maxTokens,100);assert.equal(policySource.kind,'publication');return {controller:{policyId:policyId(policy)},status:'submitted',officialSuccess:null,usage:{inputTokens:10,outputTokens:10,cost:0}};}};
 const result=await runCampaign(options);assert.equal(result.publication.policyId,policyId(candidate));assert.equal(runs,1);
 await runCampaign({...options,propose:()=>assert.fail('replayed'),evaluate:()=>assert.fail('replayed')});assert.equal(runs,1);
 await assert.rejects(runCampaign({...options,testLimits:{maxTokens:200,maxCost:1}}),/Frozen test plan/);
 await assert.rejects(loadPolicy(join(out,'selected.json')),/Synthetic/);
 const original=await readFile(join(out,'checkpoint.json'),'utf8');
 const state=JSON.parse(original);state.results.pop();
 await writeFile(join(out,'checkpoint.json'),JSON.stringify(state));
 await assert.rejects(loadPolicy(join(out,'selected.json'),{allowSynthetic:true}),/paired receipt/);
 await writeFile(join(out,'checkpoint.json'),original);
 const publication=JSON.parse(await readFile(join(out,'selected.json')));publication.policy.filter.maxChars=1900;
 await writeFile(join(out,'selected.json'),JSON.stringify(publication));await assert.rejects(loadPolicy(join(out,'selected.json'),{allowSynthetic:true}),/hash/);
});
test('held-out aggregate budget covers cache and unknown attempts never redispatch',async t=>{
 const parent=defaultPolicy(),candidate=defaultPolicy();candidate.filter.maxChars=2000;
 const common={parent,synthetic:true,allowSynthetic:true,training:[receipt(parent,'train','train',100)],
  validation:[{taskId:'validate',conditionsId:'synthetic-fixture'}],testIds:['a','b'],tests:[{taskId:'a'},{taskId:'b'}],
  limits:{maxTokens:10000,maxCost:1},testLimits:{maxTokens:100,maxCost:1},
  propose:async()=>({policy:candidate,hypothesis:'Compact bounded previews.',usage:{inputTokens:1,outputTokens:1,cost:0}}),
  evaluate:async({policy,taskId,split})=>receipt(policy,taskId,split,policyId(policy)===policyId(parent)?100:50)};
 const out=await mkdtemp(join(tmpdir(),'t-hld-test-budget-'));t.after(()=>rm(out,{recursive:true,force:true}));let calls=0;
 const options={...common,out,run:async({policy,budget})=>{calls++;assert.equal(budget.maxTokens,100);return {
  controller:{policyId:policyId(policy)},usage:{inputTokens:10,outputTokens:10,cacheReadTokens:80,cost:0}};}};
 await assert.rejects(runCampaign(options),/budget exhausted/);assert.equal(calls,1);
 await assert.rejects(runCampaign(options),/budget exhausted/);assert.equal(calls,1);
 const held=await mkdtemp(join(tmpdir(),'t-hld-test-unknown-'));t.after(()=>rm(held,{recursive:true,force:true}));let attempts=0;
 const unknown={...common,out:held,run:async()=>{attempts++;throw new Error('Unsettled transport');}};
 await assert.rejects(runCampaign(unknown),/Unsettled/);
 await assert.rejects(runCampaign(unknown),/EEXIST/);assert.equal(attempts,1);
});
test('run cannot silently discard an intended policy and unknown usage cannot train',async()=>{
 await assert.rejects(runConfigured({},{}),/exactly one/);
 await assert.rejects(runConfigured({},{baseline:true,policyPath:'missing'}),/exactly one/);
 assert.throws(()=>validateUsage({inputTokens:1,outputTokens:2,cost:0,unknown:1}),/settled/);
});
test('cached input counts against efficiency and no formerly successful paired task may regress',()=>{
 const p=defaultPolicy(),c=defaultPolicy();c.filter.maxChars=2000;
 assert.equal(selectCandidate(p,c,[{parent:receipt(p,'x','validation',100),candidate:receipt(c,'x','validation',200)}]).approved,false);
 const a=receipt(p,'x','validation',100),b={...receipt(c,'x','validation',10),score:0,officialSuccess:false};
 const d={...receipt(p,'y','validation',100),score:0,officialSuccess:false},e=receipt(c,'y','validation',10);
 assert.equal(selectCandidate(p,c,[{parent:a,candidate:b},{parent:d,candidate:e}]).approved,false);
});
