// Validate executable graphs and preserve the explicitly selected main-workflow
// mode. Candidate size and graph-edit distance are unrestricted by this layer.
import {validateWorkflow} from '../yz_source/src/workflow-evolution.mjs';

export const isMainWorkflow=graph=>graph?.hook==='agent_main';
export function enforceWorkflowUpdate(parent,candidate) {
  const before=validateWorkflow(parent),after=validateWorkflow(candidate);
  if((isMainWorkflow(before)||isMainWorkflow(after))&&!(isMainWorkflow(before)&&isMainWorkflow(after)))
    throw Error('main workflow requires explicit baseline bootstrap; learned hook migration or removal is forbidden');
  return after;
}
