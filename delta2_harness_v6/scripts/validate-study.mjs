// Use the same parser and hash functions as the installed plugin.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {parsePolicy} from '../src/evolved-policy.mjs';
import {reviewPolicyId} from '../src/review-timing.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

export function validateStudy(directory) {
  const read=name=>JSON.parse(readFileSync(path.join(directory,name+'.json'),'utf8'));
  const {studyId,...study}=read('paired-study');
  const {tasks,heldout=[],parentId,candidateId,sourceHash}=study;
  assert.equal(studyId,createHash('sha256').update(JSON.stringify(study)).digest('hex'),'Changed study');
  assert.equal(study.policyFamily,'harness-v6');
  assert.ok(!Object.hasOwn(study,'monitorEnabled') || study.monitorEnabled===false,'Monitor must stay off');
  assert.equal(sourceHash,workflowSourceIdentity().sourceHash,'Solver source differs from study');
  assert.ok(typeof study.createdAt==='string' && Number.isFinite(Date.parse(study.createdAt)),'Missing creation time');
  assert.ok(Array.isArray(tasks) && tasks.length && Array.isArray(heldout),'Invalid task list');
  const all=[...tasks,...heldout];
  assert.ok(all.every(t=>typeof t==='string' && /^[a-z0-9][a-z0-9-]*$/.test(t)) &&
    all.length===new Set(all).size,'Repeated, overlapping or invalid task');
  const policies={incumbent:parsePolicy(read('incumbent')),challenger:parsePolicy(read('challenger'))};
  assert.deepEqual(study.policies,policies,'Registration and executable policies differ');
  assert.equal(parentId,reviewPolicyId(policies.incumbent),'Wrong incumbent identity');
  assert.equal(candidateId,reviewPolicyId(policies.challenger),'Wrong challenger identity');
  assert.notEqual(parentId,candidateId,'No policy change');
  return {mode:'develop-no-monitor',validation:studyId,tasks,sourceHash,policies};
}

if (process.argv[1] && import.meta.url===pathToFileURL(process.argv[1]).href) {
  assert.equal(process.argv.length,3,'Usage: node scripts/validate-study.mjs STUDY');
  console.log(JSON.stringify(validateStudy(process.argv[2])));
}
