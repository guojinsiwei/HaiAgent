// Fabricated receipts exercise the orchestration contract only. Zero network calls.
import { defaultPolicy, policyId } from '../src/policy.mjs';
export function createLearningOptions(out) {
  const parent=defaultPolicy(), candidate=defaultPolicy();candidate.filter.maxChars=2400;
  const trial=(policy,taskId,split,tokens)=>({runId:`fixture-${taskId}-${policyId(policy)}`,
    taskId,split,policyId:policyId(policy),conditionsId:'offline-fixture',synthetic:true,
    complete:true,cleaned:true,activated:true,status:'submitted',score:1,officialSuccess:true,
    usage:{inputTokens:tokens,outputTokens:10,cacheReadTokens:100,cost:0},evidence:['Fabricated fixture only.']});
  return {out,parent,synthetic:true,allowSynthetic:true,
    training:[trial(parent,'fixture-train','train',1000)],
    validation:[{taskId:'fixture-validation',conditionsId:'offline-fixture'}],
    testIds:['fixture-test'],tests:[{taskId:'fixture-test'}],
    limits:{maxTokens:10000,maxCost:1},testLimits:{maxTokens:1000,maxCost:1},
    propose:async()=>({policy:candidate,hypothesis:'Demonstrate a smaller preview setting with fabricated data.',
      synthetic:true,usage:{inputTokens:100,outputTokens:100,cost:0}}),
    evaluate:async({policy,taskId,split})=>trial(policy,taskId,split,policyId(policy)===policyId(parent)?1000:800),
    run:async({policy})=>({status:'submitted',officialSuccess:null,synthetic:true,
      controller:{policyId:policyId(policy)},usage:{inputTokens:100,outputTokens:10,cost:0}})};
}
