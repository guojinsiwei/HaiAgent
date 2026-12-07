import test from 'node:test';
import assert from 'node:assert/strict';
import {normalizeWorkflowProposal,normalizeResponseForRequest,workflowDigest} from '../lib/workflow-proposal.mjs';
import {BASE_MAIN_WORKFLOW} from '../yz_source/src/main-workflow.mjs';
import {validateWorkflow} from '../yz_source/src/workflow-evolution.mjs';
const base=()=>structuredClone(BASE_MAIN_WORKFLOW);
const review=(action='no_change')=>({experiences:[],retire_ids:[],reason:'Synthetic graph review',workflow_decision:{action,reason:'Observed handoff needs review'}});
const changed=parent=>({...review('change'),workflow_patch:{base_sha256:workflowDigest(parent),upsert_nodes:[],remove_node_ids:[],max_model_requests:40},workflow_sources:[{task_id:'unit-fixture'}]});

test('explicit no_change is permitted while missing and contradictory decisions fail',()=>{
  assert.equal(normalizeWorkflowProposal(review(),base(),{requireDecision:true}).decision.action,'no_change');
  const omitted=review();delete omitted.workflow_decision;
  assert.throws(()=>normalizeWorkflowProposal(omitted,base(),{requireDecision:true}),/required/);
  assert.deepEqual(normalizeWorkflowProposal(omitted,base()).proposal,omitted);
  assert.throws(()=>normalizeWorkflowProposal(review('change'),base()),/requires/);
  assert.throws(()=>normalizeWorkflowProposal({...review(),workflow:base(),workflow_sources:[]},base()),/no_change/);
});
test('patch binds exact parent, preserves input, expands before native validation',()=>{
  const parent=base(),raw=changed(parent),before=structuredClone(raw);
  const normalized=normalizeWorkflowProposal(raw,parent,{requireDecision:true});
  assert.equal(normalized.proposal.workflow.max_model_requests,40);
  assert.deepEqual(normalized.proposal.workflow.nodes,parent.nodes);
  assert.equal(validateWorkflow(normalized.proposal.workflow).hook,'agent_main');
  assert.deepEqual(raw,before);
  raw.workflow_patch.base_sha256='0'.repeat(64);
  assert.throws(()=>normalizeWorkflowProposal(raw,parent),/parent hash/);
});
test('patch cannot hide identical graphs, duplicate edits or unsupported fields',()=>{
  for(const mutate of [p=>delete p.workflow_patch.max_model_requests,
    p=>p.workflow_patch.remove_node_ids=['unknown'],p=>p.workflow_patch.hook='before_solver',
    p=>p.workflow_patch.upsert_nodes=[base().nodes[0],base().nodes[0]]]) {
    const raw=changed(base());mutate(raw);assert.throws(()=>normalizeWorkflowProposal(raw,base()));
  }
});
test('reordering the serialized node array does not change the workflow',()=>{
  const parent=base(), workflow=base();
  workflow.nodes.reverse();
  const proposal={...review('change'),workflow,workflow_sources:[{task_id:'fixture'}]};
  assert.throws(()=>normalizeWorkflowProposal(proposal,parent),/identical graph/);
});
test('raw response reconstruction uses request parent and strict review contract',()=>{
  const parent=base(),raw=changed(parent);
  const request=Buffer.from(JSON.stringify({messages:[{role:'user',content:JSON.stringify({existing_workflow:parent,
    workflow_review_contract:{require_decision:true}})},{role:'user',content:'Return JSON only.'}]}));
  assert.equal(normalizeResponseForRequest(raw,request).workflow.max_model_requests,40);
  const missing=review();delete missing.workflow_decision;
  assert.throws(()=>normalizeResponseForRequest(missing,request),/required/);
});
