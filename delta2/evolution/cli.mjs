import {createHash, randomUUID} from 'node:crypto';
import {existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {assess, validationId} from './assess.mjs';
import {loadTraining, propose} from './propose.mjs';
import {readWorkflow, seedWorkflow} from '../src/workflow.mjs';

const read = file => JSON.parse(readFileSync(file, 'utf8'));
const usage = `node evolution/cli.mjs seed OUT
  propose TRAIN.json OUT [ACTIVE.json]
  export CANDIDATE-OR-ACTIVE.json OUT
  register CANDIDATE.json TASK-IDS.json OUT
  assess ROSTER.json PAIRS.json CANDIDATE.json OUT [ACTIVE.json]`;

// Content-address the entire artifact: identical programs can have different ancestry.
// A concurrent or retried invocation can only publish an identical snapshot here.
function publish(directory, type, object) {
  const bytes = JSON.stringify(object, null, 2) + '\n';
  const hash = createHash('sha256').update(bytes).digest('hex');
  mkdirSync(directory, {recursive:true});
  const filename = path.resolve(directory, type + '-' + hash + '.json');
  const temporary = filename + '.' + randomUUID() + '.tmp';
  if (existsSync(filename)) {
    if (readFileSync(filename,'utf8') !== bytes) throw Error('Corrupted published artifact: ' + filename);
  } else {
    writeFileSync(temporary, bytes, {encoding:'utf8', flag:'wx'});
    try {
      renameSync(temporary, filename);
    } catch (error) {
      if (!existsSync(filename) || readFileSync(filename, 'utf8') !== bytes) throw error;
    } finally {
      if (existsSync(temporary)) unlinkSync(temporary);
    }
  }
  console.log(filename);
}

function parentFrom(file) {
  if (!file) return seedWorkflow();
  readWorkflow(file);
  const parent = read(file);
  if (parent.stage !== 'active') throw Error('Expected a promoted active parent');
  return parent;
}

function main([command, ...args]) {
  if (command === 'seed' && args.length === 1) {
    publish(args[0], 'seed', seedWorkflow());
  } else if (command === 'propose' && [2,3].includes(args.length)) {
    const [manifest, out, parent] = args;
    publish(out, 'candidate', propose(parentFrom(parent), loadTraining(manifest)));
  } else if (command === 'export' && args.length === 2) {
    publish(args[1], 'program', readWorkflow(args[0]));
  } else if (command === 'register' && args.length === 3) {
    const [file, tasks, out] = args;
    readWorkflow(file);
    const candidate = read(file);
    if (candidate.stage !== 'candidate') throw Error('Expected a candidate');
    const taskIds = read(tasks);
    if (!Array.isArray(taskIds) || !taskIds.length || new Set(taskIds).size !== taskIds.length ||
        taskIds.some(id => typeof id !== 'string' || !id.trim() || candidate.excludedTaskIds.includes(id))) {
      throw Error('Validation requires distinct, held-out task IDs');
    }
    const parentId = candidate.parentId, candidateId = candidate.id;
    publish(out, 'roster', {schema:1, split:'validation', parentId, candidateId, taskIds,
      validationId:validationId(parentId,candidateId,taskIds)});
  } else if (command === 'assess' && [4,5].includes(args.length)) {
    const [rosterFile, trialFile, candidateFile, out, parent] = args;
    const roster = read(rosterFile);
    const pairs = read(trialFile);
    if (!Array.isArray(pairs)) throw Error('Expected an array of trial directory pairs');
    const decision = assess(parentFrom(parent), read(candidateFile), {...roster, pairs}, path.dirname(path.resolve(trialFile)));
    const {active, ...report} = decision;
    publish(out, 'decision', {...report, validationId:roster.validationId});
    if (decision.accepted) publish(out, 'active', active);
    else process.exitCode = 2;
  } else throw Error(usage);
}

try { main(process.argv.slice(2)); }
catch (error) { console.error(error.message); process.exitCode = 1; }
