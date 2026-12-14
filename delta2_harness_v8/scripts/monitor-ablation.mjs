// This module is installed in /opt/kz alongside the two registered policy files.
import {readFileSync,writeFileSync} from 'node:fs';
import {apply as applyDelta} from '/opt/hld-old/src/plugin.mjs';
import {parsePolicy} from '/opt/hld-old/src/evolved-policy.mjs';
import {reviewPolicyId} from '/opt/hld-old/src/review-timing.mjs';
export {name,inject} from '/opt/hld-old/src/plugin.mjs';

export async function apply(ctx,input) {
  const {DELTA_MONITOR_ARM:arm,DELTA_TRIAL_ARM:trialArm,DELTA_REVIEW_POLICY:file,
    DELTA2_TASK_ID:task,DELTA2_VALIDATION_ID:validation,DELTA_V8_POLICY_ID:expected}=process.env;
  if (arm!=='monitor-off' || !['incumbent','challenger'].includes(trialArm) ||
      file!=='/opt/kz/review-'+trialArm+'.json' || !task || !/^[0-9a-f]{64}$/.test(validation) ||
      process.env.HLD_PLANNER_PROTOCOL!=='3' || process.env.DELTA2_WORKFLOW!==undefined ||
      input.enabled!==true || input.full!==true || input.monitorEnabled!==false ||
      input.semanticPlannerEnabled!==true || input.criticEnabled!==true ||
      (input.explorationEnabled!==undefined && input.explorationEnabled!==true) ||
      input.delta2Workflow!=null || (input.deltaReviewPolicy!=null && input.deltaReviewPolicy!==file))
    throw Error('Unexpected active v8 configuration');
  const policy=parsePolicy(JSON.parse(readFileSync(file,'utf8')));
  const policyId=reviewPolicyId(policy);
  if (policyId!==expected) throw Error('Wrong registered v8 policy');
  const installed=await applyDelta(ctx,input);
  writeFileSync('/logs/agent/live/monitor-ablation.json',JSON.stringify({
    arm,trialArm,task,validation,policy,policyId,monitorEnabled:input.monitorEnabled,
    plannerEnabled:input.semanticPlannerEnabled,plannerProtocol:3,criticEnabled:input.criticEnabled
  }));
  return installed;
}
