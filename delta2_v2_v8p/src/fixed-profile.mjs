// Fixed v2 timing under the v8p execution protocol. A v2-format policy would
// bypass v8p's receipt handling and the ordinary decision journal.
import {readFileSync, realpathSync} from 'node:fs';
import path from 'node:path';
import {seedPolicy} from './evolved-policy.mjs';
import {reviewPolicyId} from './review-timing.mjs';

export const policy = seedPolicy();
export const policyId = reviewPolicyId(policy);
export const roles = Object.freeze({
  enabled:true, full:true, semanticPlannerEnabled:true, explorationEnabled:true,
  criticEnabled:true, monitorEnabled:false
});

const expectedEnv = {
  HLD_PLANNER_PROTOCOL:'3', DELTA_MONITOR_ARM:'monitor-off',
  DELTA_TRIAL_ARM:'incumbent', DELTA_V8_POLICY_ID:policyId
};

// Hosts may supply the same external pin as the original experiment. Check
// both sources independently. Neither one is allowed to hide a stale override.
export function fixedInput(input, workspace, env = process.env) {
  const {deltaReviewPolicy, delta2Workflow, ...options} = input;
  if (delta2Workflow != null || env.DELTA2_WORKFLOW !== undefined ||
      'reviewTimingPolicy' in options)
    throw Error('Fixed v2 + v8p requires the seed workflow and incumbent policy');
  for (const [name, value] of Object.entries(expectedEnv))
    if (env[name] !== undefined && env[name] !== value)
      throw Error('Fixed v2 + v8p conflicts with ' + name);
  for (const [name, value] of Object.entries(roles))
    if (name in options && options[name] !== value)
      throw Error('Fixed v2 + v8p requires ' + name + '=' + value);
  for (const file of new Set([deltaReviewPolicy, env.DELTA_REVIEW_POLICY])) {
    if (file == null) continue;
    if (typeof file !== 'string' || !path.isAbsolute(file))
      throw Error('The review policy requires an absolute file path');
    const target = realpathSync(file);
    const relative = path.relative(workspace, target);
    if (relative !== '..' && !relative.startsWith('..' + path.sep) && !path.isAbsolute(relative))
      throw Error('The review policy must be pinned outside the task workspace');
    if (reviewPolicyId(JSON.parse(readFileSync(target, 'utf8'))) !== policyId)
      throw Error('This build only accepts the v8p incumbent policy');
  }
  return {
    semanticReconnaissanceSteps:3, semanticRouteWindow:12, semanticPlannerCooldown:4,
    semanticMaxRoutes:12, fullContextChars:24000, memoryReserveChars:8000,
    repeatedFailureThreshold:3, diagnosticAdvisorThreshold:14, maxAdvisorCalls:6,
    advisorCooldownTools:5, maxRequests:400, maxTools:600, wallSeconds:7200,
    ...options, ...roles
  };
}
