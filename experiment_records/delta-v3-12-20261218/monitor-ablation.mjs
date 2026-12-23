import {readFileSync, writeFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
import {apply as applyDelta} from '/opt/hld-old/src/plugin.mjs';
export {name, inject} from '/opt/hld-old/src/plugin.mjs';

export async function apply(ctx, input) {
  const {DELTA_MONITOR_ARM:arm, DELTA_TRIAL_ARM:trialArm, DELTA_V3_SOURCE_HASH:sourceHash,
    DELTA2_TASK_ID:task, DELTA2_VALIDATION_ID:validation, DELTA_REVIEW_POLICY:path} = process.env;
  const policy = path ? JSON.parse(readFileSync(path,'utf8')) : null;
  const plannerProtocol = Number(process.env.HLD_PLANNER_PROTOCOL);
  const original = trialArm === 'delta';
  const lock = JSON.parse(readFileSync('/opt/kz/pilot-source-lock.json','utf8'));
  const entries = Object.keys(lock.sources).sort().map(name=>[name,lock.sources[name]]);
  const identity = createHash('sha256').update(JSON.stringify(original ? Object.fromEntries(entries) : entries)).digest('hex');
  if (!['delta','v2','v3'].includes(trialArm) || identity !== sourceHash ||
      arm !== (original ? 'monitor-on':'monitor-off') || input.monitorEnabled !== original ||
      !task || !validation || !input.enabled || !input.full || !input.semanticPlannerEnabled ||
      !input.criticEnabled || plannerProtocol !== 3 || process.env.DELTA2_WORKFLOW ||
      (original ? policy !== null : policy?.version !== 2 || policy.stallThreshold !== 3)) {
    throw Error('Unexpected matched trial configuration');
  }
  const installed = await applyDelta(ctx,input);
  writeFileSync('/logs/agent/live/monitor-ablation.json',JSON.stringify({
    arm,trialArm,task,validation,policy,sourceHash,plannerProtocol,
    monitorEnabled:input.monitorEnabled,advisorEnabled:trialArm!=='v3',
    plannerEnabled:input.semanticPlannerEnabled,criticEnabled:input.criticEnabled
  }));
  return installed;
}
