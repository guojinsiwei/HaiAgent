import {readFileSync, writeFileSync} from 'node:fs';
import {apply as applyDelta} from '/opt/hld-old/src/plugin.mjs';
export {name, inject} from '/opt/hld-old/src/plugin.mjs';

export async function apply(ctx, input) {
  const arm = process.env.DELTA_MONITOR_ARM;
  const trialArm = process.env.DELTA_TRIAL_ARM ?? arm;
  const policy = JSON.parse(readFileSync(process.env.DELTA_REVIEW_POLICY, 'utf8'));
  const fixed = policy.version === 2 && policy.stallThreshold === 3;
  const v4 = policy.version === 4 && policy.stallThreshold === 3;
  const read2 = v4 && policy.readRepeats === 2 && policy.failedChecks === 0;
  const read3 = v4 && policy.readRepeats === 3 && policy.failedChecks === 0;
  const check2 = v4 && policy.readRepeats === 0 && policy.failedChecks === 2;
  const v5 = policy.version === 5 && policy.stallThreshold === 3 && Object.keys(policy).length === 3;
  const history3 = v5 && policy.historyRepeats === 3;
  const history5 = v5 && policy.historyRepeats === 5;
  const noMonitorPolicy = arm === 'monitor-off' && ({
    fixed, read2, read3, check2, history3, history5,
    evolved: policy.version === 3 || read2 || read3 || check2 || history3 || history5,
    early: policy.version === 3 && policy.blockedReviewAfter === 4,
    late: policy.version === 3 && policy.blockedReviewAfter === 8,
  })[trialArm] === true;
  const treatmentValid = trialArm === arm ? fixed : noMonitorPolicy;
  if (!['monitor-on', 'monitor-off'].includes(arm) || input.monitorEnabled !== (arm === 'monitor-on') ||
      (input.deltaReviewPolicy != null && input.deltaReviewPolicy !== process.env.DELTA_REVIEW_POLICY) ||
      input.enabled !== true || input.full !== true || input.semanticPlannerEnabled !== true ||
      input.criticEnabled !== true || !treatmentValid) {
    throw Error('Unexpected active Monitor ablation configuration');
  }
  const installed = await applyDelta(ctx, input);
  writeFileSync('/logs/agent/live/monitor-ablation.json', JSON.stringify({
    arm, trialArm, task: process.env.DELTA2_TASK_ID, validation: process.env.DELTA2_VALIDATION_ID,
    policy, monitorEnabled: input.monitorEnabled, plannerEnabled: input.semanticPlannerEnabled,
    criticEnabled: input.criticEnabled
  }));
  return installed;
}
