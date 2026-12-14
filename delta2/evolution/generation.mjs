import {createHash} from 'node:crypto';
import {existsSync, mkdirSync, mkdtempSync, readFileSync, realpathSync, renameSync, rmdirSync, unlinkSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {checkWorkflow, seedWorkflow} from '../src/workflow.mjs';
import {propose} from './propose.mjs';
import {assess, validationId} from './assess.mjs';

const hash = fields => createHash('sha256').update(JSON.stringify(fields)).digest('hex');
const read = file => JSON.parse(readFileSync(file,'utf8'));
const recordFile = directory => path.join(directory,'record.json');

// Publishing a populated directory is atomic, and a second rename cannot
// replace its contents. Readers never see a partially written receipt.
function publish(directory, value) {
  const file = recordFile(directory);
  if (!existsSync(file)) {
    mkdirSync(path.dirname(directory),{recursive:true});
    const temporary = mkdtempSync(path.join(path.dirname(directory),'.tmp-')), pending = recordFile(temporary);
    try {
      writeFileSync(pending,JSON.stringify(value,null,2)+'\n',{flag:'wx',mode:0o600});
      try { renameSync(temporary,directory); }
      catch (error) { if (!existsSync(file)) throw error; }
    } finally {
      if (existsSync(pending)) unlinkSync(pending);
      if (existsSync(temporary)) rmdirSync(temporary);
    }
  }
  if (!isDeepStrictEqual(read(file),value)) throw Error('Conflicting immutable generation artifact: '+file);
  return file;
}

/**
 * Run one generation. runOrResume is an operator-provided, durable, idempotent
 * host scheduler keyed by runKey. It resolves with the completed absolute
 * Harbor trial directory. A rejected promise leaves the same key available
 * for resumption; a lost network reply must never trigger a new attempt.
 */
export async function runGeneration({parent=seedWorkflow(), training, taskIds, directory, runOrResume}) {
  if (typeof directory !== 'string' || !directory.trim() || typeof runOrResume !== 'function')
    throw Error('Expected an operator directory and a runOrResume callback');
  let candidate;
  try { candidate = propose(parent,training); }
  catch (error) {
    if (error.message === 'No supported workflow mutation across distinct training tasks')
      return {nextParent:parent,candidate:null,decision:null,reason:'no_supported_mutation'};
    throw error;
  }
  const rosterId = validationId(parent.id,candidate.id,taskIds);
  if (taskIds.some(id => candidate.excludedTaskIds.includes(id))) throw Error('Validation overlaps prior tasks');
  const roster = {schema:1,split:'validation',parentId:parent.id,candidateId:candidate.id,
    taskIds:[...taskIds],validationId:rosterId};
  const root = path.resolve(directory,hash([candidate.proposalId,rosterId]).slice(0,32));
  publish(path.join(root,'parent'),parent);
  publish(path.join(root,'candidate'),candidate);
  publish(path.join(root,'roster'),roster);
  const snapshots = {parent,candidate}, programs = {};
  for (const [arm,snapshot] of Object.entries(snapshots)) {
    programs[arm] = publish(path.join(root,'programs',arm),checkWorkflow(snapshot));
  }
  const pairs = [];
  for (const [i,taskId] of roster.taskIds.entries()) {
    const pair = {taskId};
    // Alternate which member runs first to avoid always giving one arm
    // the same position in a changing provider or machine load.
    for (const arm of i % 2 === 0 ? ['parent','candidate'] : ['candidate','parent']) {
      const workflowId = snapshots[arm].id;
      const runKey = hash(['delta2-generation-v1',rosterId,arm,taskId]);
      const slot = path.join(root,'trials',i+'-'+arm), file = recordFile(slot);
      if (!existsSync(file)) {
        const trial = await runOrResume({runKey,arm,taskId,workflowId,validationId:rosterId,programPath:programs[arm]});
        if (typeof trial !== 'string' || !path.isAbsolute(trial)) throw Error('Expected completed absolute Harbor trial path');
        publish(slot,{runKey,arm,taskId,workflowId,validationId:rosterId,trial:realpathSync(trial)});
      }
      const receipt = read(file);
      if (receipt.runKey !== runKey || receipt.arm !== arm || receipt.workflowId !== workflowId ||
          receipt.taskId !== taskId || receipt.validationId !== rosterId || !path.isAbsolute(receipt.trial))
        throw Error('Stored run receipt differs from predeclared trial');
      pair[arm] = receipt.trial;
    }
    pairs.push(pair);
  }
  publish(path.join(root,'pairs'),pairs);
  const decision = assess(parent,candidate,{...roster,pairs},root);
  publish(path.join(root,'decision'),decision);
  const nextParent = decision.accepted ? decision.active : parent;
  publish(path.join(root,'next-parent'),nextParent);
  return {directory:root,candidate,decision,nextParent,reason:decision.reason};
}
