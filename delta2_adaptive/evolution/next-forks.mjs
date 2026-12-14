// Select development opportunities by disagreement, without using the
// diagnostic trajectories' final outcomes to choose tasks or actions.
import assert from 'node:assert/strict';
import {readFileSync,writeFileSync} from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createHash} from 'node:crypto';
import {independentFamily,independentPolicies,auditForkRecords} from './fork-selection.mjs';
import {workflowSourceIdentity} from '../src/workflow-runtime.mjs';

const sha=value=>createHash('sha256').update(value).digest('hex');
export function proposeForks(trials,developmentTasks,audit) {
  const excluded=new Set(developmentTasks);
  const groups=['previousMonitorOff','legacyDiagnostic'];
  for (const t of trials) if (!groups.includes(t.group)) excluded.add(t.task);
  const opportunities=new Map();
  for (const t of trials) {
    if (excluded.has(t.task) || !groups.includes(t.group) || !t.points || t.omittedClock || t.defined!==t.points) continue;
    for (const [arm,candidate] of Object.entries(audit.candidates)) {
      const [support]=Object.values(candidate.triggers);
      const change=t.first[arm];
      // Once the fixed policy leaves the logged path, no later observation
      // in that trial is admissible, even if the two schedulers later agree.
      if (!change || change.point>=(t.first.v2?.point??Infinity) ||
          change.observed!=='continue' || change.action!=='review' ||
          !Object.hasOwn(candidate.triggers,change.reason)) continue;
      const key=t.sha256+'/'+change.point;
      if (!opportunities.has(key)) opportunities.set(key,{task:t.task,group:t.group,journal:t.sha256,
        point:change.point,revision:change.revision,actions:change.actions,latest:change.latest,
        reason:change.reason,evidence:change.evidenceIds,candidates:[],preliminaryBenefit:false});
      const item=opportunities.get(key);
      item.candidates.push(arm);
      item.preliminaryBenefit ||= candidate.globalBenefit && (support.gains>0 || support.savings>0);
    }
  }
  // Cover distinct tasks before requesting another threshold on the same one.
  const ordered=[...opportunities.values()].sort((a,b)=>groups.indexOf(a.group)-groups.indexOf(b.group) ||
    Number(b.preliminaryBenefit)-Number(a.preliminaryBenefit) || b.candidates.length-a.candidates.length ||
    a.point-b.point || a.task.localeCompare(b.task,'en'));
  const covered=new Set(),primary=[],alternatives=[];
  for (const item of ordered) {
    (covered.has(item.task)?alternatives:primary).push(item);
    covered.add(item.task);
  }
  return {primary,alternatives};
}

function main(dir) {
  const load=name=>readFileSync(path.join(dir,name));
  const {selectionId,...selection}=JSON.parse(load('development/selection.json'));
  assert.equal(selectionId,sha(JSON.stringify(selection)));
  assert.equal(selection.policyFamily,independentFamily);
  const records=load('development/fork-development.json');
  assert.equal(sha(records),selection.dataSha256);
  const parsed=JSON.parse(records);
  assert.deepEqual(parsed.map(r=>r.task),selection.developmentTasks);
  const {promotionAudit}=auditForkRecords(parsed,independentFamily);
  assert.deepEqual(promotionAudit,selection.promotionAudit);
  const replay=load('journal-replay.json');
  const {trials,sourceHash,policies}=JSON.parse(replay);
  const modules=Object.entries(selection.sourceHashes).filter(([f])=>f.startsWith('src/')).map(([f,h])=>[f.slice(4),h]);
  assert.equal(sourceHash,sha(JSON.stringify(modules)));
  assert.equal(sourceHash,workflowSourceIdentity().sourceHash);
  for (const [name,policy] of Object.entries(independentPolicies))
    assert.deepEqual(policies[name==='fixed'?'v2':name],policy);
  const plan={schema:1,selectionId,sourceHash,replaySha256:sha(replay),deployment:false,
    scope:'Development proposals only. Reproduce the decision on a Monitor-off prefix and verify both branches before assigning any outcome.',
    ...proposeForks(trials,selection.developmentTasks,promotionAudit)};
  writeFileSync(path.join(dir,'next-forks.json'),JSON.stringify(plan,null,2)+'\n');
  console.log(JSON.stringify(plan.primary.map(({task,candidates,latest})=>({task,candidates,latest}))));
}
if(process.argv[1]&&import.meta.url===pathToFileURL(path.resolve(process.argv[1])).href) main(process.argv[2]);
