import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {auditForkRecords, auditWholeTaskProof, policiesFor, independentFamily, historyFamily} from './fork-selection.mjs';
import {selectionFor} from './fit-no-monitor.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const sha = b => createHash('sha256').update(b).digest('hex');

// Recompute the decision from development observations at the deployment entry point.
// Retrospective scorers can still read and reproduce the original frozen selection.
export function verifyPromotion(directory) {
  const read = name => readFileSync(path.join(directory,name));
  const {selectionId,...selection} = JSON.parse(read('selection.json'));
  assert.equal(sha(JSON.stringify(selection)),selectionId,'Changed selection record');
  const history=selection.schema===4, single=history||selection.schema===3;
  assert.ok(single||selection.schema===2,'Selection predates per-trigger validation');
  assert.equal(selection.policyFamily,history?historyFamily:single?independentFamily:undefined,'Unrecognized policy family');
  const arms=policiesFor(selection.policyFamily);
  if (history) {
    assert.ok(Array.isArray(selection.evidence) && path.isAbsolute(selection.developmentCampaign),
      'History promotion requires the original whole-task campaign');
    // Re-read clean official results, native planner receipts and physical usage.
    // Changing an outcome and recomputing the JSON hashes cannot grant promotion.
    assert.deepEqual(selectionFor(selection.developmentCampaign),{...selection,selectionId},
      'History selection differs from the measured development campaign');
  }
  if (single) {
    assert.deepEqual(selection.baselinePolicy,arms.fixed,'Different control policy');
    const modules=Object.entries(selection.sourceHashes).filter(([key])=>key.startsWith('src/'))
      .map(([key,h])=>[key.slice(4),h]).sort(([a],[b])=>a<b?-1:a>b?1:0);
    assert.equal(Array.isArray(selection.evidence)?selection.sourceHash:sha(JSON.stringify(modules)),
      workflowSourceIdentity().sourceHash,'Runtime changed since candidate selection');
    const name=Array.isArray(selection.evidence)?'fork-selection.mjs':'evolution/fork-selection.mjs';
    assert.equal(selection.sourceHashes[name],sha(readFileSync(new URL('./fork-selection.mjs',import.meta.url))),
      'Candidate selection implementation changed');
  }
  let audit, tasks;
  if (Array.isArray(selection.evidence)) {
    assert.equal(sha(JSON.stringify(selection.evidence)),selection.dataSha256,'Changed development trial evidence');
    audit = auditWholeTaskProof(selection.evidence,selection.policyFamily);
    tasks = [...new Set(selection.evidence.map(row=>row.task))];
  } else {
    const bytes = read('fork-development.json');
    assert.equal(sha(bytes),selection.dataSha256,'Changed paired fork observations');
    const records = JSON.parse(bytes);
    audit = auditForkRecords(records,selection.policyFamily);
    tasks = records.map(row=>row.task);
  }
  assert.deepEqual([...tasks].sort(),[...selection.developmentTasks].sort(),'Development roster mismatch');
  assert.deepEqual(audit.promotionAudit,selection.promotionAudit,'Trigger coverage or task-level support changed');
  assert.deepEqual(audit.scores,selection.scores,'Development scores changed');
  assert.equal(audit.selected,selection.selected,'Candidate differs from recomputed selection');
  assert.deepEqual(selection.selectedPolicy,arms[audit.selected],'Selected policy parameters changed');
  assert.ok(audit.selected!=='fixed' && selection.decision==='promote','Development evidence retains fixed timing');
  return audit.selected;
}

if (process.argv[1] && import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) {
  assert.equal(process.argv.length,3,'Usage: verify-promotion.mjs STUDY_DIR');
  console.log(verifyPromotion(process.argv[2]));
}
