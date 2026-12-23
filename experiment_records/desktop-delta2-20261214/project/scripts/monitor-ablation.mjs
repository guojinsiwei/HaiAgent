import {readFileSync, writeFileSync} from 'node:fs';
import {apply as applyDelta} from '/opt/hld-old/src/plugin.mjs';
export {name, inject} from '/opt/hld-old/src/plugin.mjs';

export async function apply(ctx, input) {
  const arm = process.env.DELTA_MONITOR_ARM;
  const policy = JSON.parse(readFileSync(process.env.DELTA_REVIEW_POLICY, 'utf8'));
  if (!['monitor-on', 'monitor-off'].includes(arm) || input.monitorEnabled !== (arm === 'monitor-on') ||
      input.enabled !== true || input.full !== true || input.semanticPlannerEnabled !== true ||
      input.criticEnabled !== true || policy.version !== 2 || policy.stallThreshold !== 3) {
    throw Error('Unexpected active Monitor ablation configuration');
  }
  const installed = await applyDelta(ctx, input);
  writeFileSync('/logs/agent/live/monitor-ablation.json', JSON.stringify({
    arm, task: process.env.DELTA2_TASK_ID, validation: process.env.DELTA2_VALIDATION_ID,
    policy, monitorEnabled: input.monitorEnabled, plannerEnabled: input.semanticPlannerEnabled,
    criticEnabled: input.criticEnabled
  }));
  return installed;
}
