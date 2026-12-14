import {createHash,randomUUID} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {createPolicy,extractEpisodes,loadRoutePolicy,proposePolicy} from '../src/route-evolution.mjs';

function readJson(file) { return JSON.parse(fs.readFileSync(file,'utf8')); }
const hash = bytes => createHash('sha256').update(bytes).digest('hex');

// Publish complete, immutable artifacts without replacing another worker's
// snapshot. A retry can only reuse a file with the same bytes.
function publish(dir,name,object) {
  fs.mkdirSync(dir,{recursive:true});
  const file = path.join(dir,name + '.json'), tmp = file + '.' + randomUUID() + '.tmp';
  const bytes = JSON.stringify(object,null,2) + '\n';
  fs.writeFileSync(tmp,bytes,{flag:'wx'});
  try {
    try { fs.linkSync(tmp,file); }
    catch (error) {
      if (error.code !== 'EEXIST' || fs.readFileSync(file,'utf8') !== bytes) throw error;
    }
  } finally { fs.unlinkSync(tmp); }
  return file;
}

export function readTrainingRun(entry,base) {
  const trial = path.resolve(base,entry.trial);
  const result = readJson(path.join(trial,'result.json'));
  const exit = readJson(path.join(trial,'agent/live/agent-exit.json'));
  const rewardText = fs.readFileSync(path.join(trial,'verifier/reward.txt'),'utf8').trim();
  const reward = result.verifier_result?.rewards?.reward;
  if (!result.finished_at || result.exception_info !== null || result.task_name !== entry.taskId ||
      result.trial_name !== path.basename(trial) || !result.id ||
      ![0,1].includes(reward) || !/^(?:0|1)(?:\.0+)?$/.test(rewardText) || Number(rewardText) !== reward ||
      exit.exit_code !== 0 || exit.timed_out || exit.signal || exit.stopped_by ||
      ['provider-stop.json','budget-stop.json'].some(name => fs.existsSync(path.join(trial,'agent/live',name))) ||
      (result.agent_result?.metadata?.agent_return_code ?? 0) !== 0)
    throw new Error('Mismatched, interrupted or unofficial training trial: ' + trial);
  const dir = path.join(trial,'agent/live/kz');
  const journals = fs.readdirSync(dir).filter(name => name.endsWith('.jsonl'));
  if (journals.length !== 1) throw new Error('Expected one task-local journal: ' + dir);
  const bytes = fs.readFileSync(path.join(dir,journals[0]));
  const journalSha256 = hash(bytes);
  if (Object.hasOwn(entry,'journalSha256') && entry.journalSha256 !== journalSha256)
    throw new Error('Training journal checksum mismatch: ' + entry.taskId);
  const events = bytes.toString('utf8').trim().split(/\r?\n/).map(line => JSON.parse(line));
  if (new Set(events.map(e => e.session)).size !== 1 || !events[0].session)
    throw new Error('Mixed or missing journal session');
  return {taskId:entry.taskId,reward,events,trialId:result.id,journalSha256};
}

async function main([mode,manifestFile,outDir,policyFile]) {
  if (!['propose','assess'].includes(mode) || !manifestFile || !outDir || (mode === 'assess' && !policyFile))
    throw new Error('Usage: node evolution/cli.mjs propose TRAIN.json OUT [ACTIVE.json] | assess VALIDATION.json OUT CANDIDATE.json');
  const raw = fs.readFileSync(manifestFile), manifest = JSON.parse(raw);
  const base = path.dirname(path.resolve(manifestFile));
  if (mode === 'propose') {
    if (manifest.schema !== 1 || manifest.split !== 'train' || !Array.isArray(manifest.runs))
      throw new Error('Expected a training manifest');
    const parent = policyFile ? loadRoutePolicy(policyFile) : null;
    const runs = manifest.runs.map(entry => readTrainingRun(entry,base));
    const policy = proposePolicy(runs,parent);
    const report = {manifestSha256:hash(raw),candidate:policy.id,parent:policy.parentId,
      runs:runs.map(({events,...r}) => ({...r,episodes:extractEpisodes(events)}))};
    publish(outDir,'training-' + hash(JSON.stringify(report)),report);
    console.log(publish(outDir,'candidate-' + policy.id,policy));
    return;
  }
  const {assessCandidate} = await import('./gate.mjs');
  const candidate = loadRoutePolicy(policyFile);
  if (candidate.stage !== 'candidate') throw new Error('Expected a candidate snapshot');
  const parent = manifest.parentPolicy ? loadRoutePolicy(path.resolve(base,manifest.parentPolicy)) : null;
  if (candidate.parentId !== (parent?.id ?? null)) throw new Error('Missing or mismatched parent release');
  const decision = await assessCandidate(candidate,manifest,base,parent);
  const report = {candidateId:candidate.id,manifestSha256:hash(raw),...decision};
  console.log(publish(outDir,'assessment-' + hash(JSON.stringify(report)),report));
  if (!decision.accepted) { process.exitCode = 2; return; }
  const release = createPolicy({stage:'active',parentId:candidate.id,rules:candidate.rules,
    excludedTaskIds:[...candidate.excludedTaskIds,...decision.validationTaskIds]});
  console.log(publish(outDir,'active-' + release.id,release));
}

if (process.argv[1] && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href) {
  main(process.argv.slice(2)).catch(error => { console.error(error.message); process.exitCode = 1; });
}
