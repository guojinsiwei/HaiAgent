import {createHash} from 'node:crypto';
import {existsSync, readFileSync, readdirSync} from 'node:fs';
import path from 'node:path';
import {isDeepStrictEqual} from 'node:util';
import {checkWorkflow, makeWorkflow, schedules, scheduleLevel, seedWorkflow, workflowTriggers} from '../src/workflow.mjs';

const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const read = file => JSON.parse(readFileSync(file, 'utf8'));
const hashPattern = /^[a-f0-9]{64}$/;
const taskPattern = /^[a-zA-Z0-9][a-zA-Z0-9_./:-]{0,255}$/;
const distinctSorted = items => [...new Set(items)].sort();
function requireThat(condition, reason) { if (!condition) throw new Error(reason); }
function taskIds(ids) {
  return Array.isArray(ids) && ids.every(id => typeof id === 'string' && taskPattern.test(id)) &&
    isDeepStrictEqual(ids, distinctSorted(ids));
}

// Read scores, exits and the complete session from the benchmark host.
// Paths and task IDs never become part of the solver's executable workflow.
export function loadTraining(file) {
  const manifest = read(file);
  requireThat(manifest.schema === 1 && manifest.split === 'train' && Array.isArray(manifest.runs),
    'Expected training manifest');
  const runs = manifest.runs.map(entry => {
    const trial = path.resolve(path.dirname(file), entry.trial);
    const live = path.join(trial,'agent/live');
    const result = read(path.join(trial,'result.json'));
    const exit = read(path.join(live,'agent-exit.json'));
    const reward = result.verifier_result?.rewards?.reward;
    const official = readFileSync(path.join(trial,'verifier/reward.txt'),'utf8').trim();
    requireThat(typeof entry.taskId === 'string' && taskPattern.test(entry.taskId) &&
      entry.taskId === result.task_name && result.trial_name === path.basename(trial) &&
      result.id && result.finished_at && result.exception_info === null && exit.exit_code === 0 &&
      !exit.signal && !exit.timed_out && !exit.stopped_by &&
      (result.agent_result?.metadata?.agent_return_code ?? 0) === 0 &&
      !['provider-stop.json','budget-stop.json'].some(name => existsSync(path.join(live,name))) &&
      Number.isFinite(reward) && reward >= 0 && reward <= 1 &&
      /^(?:0(?:\.\d+)?|1(?:\.0+)?)$/.test(official) && Number(official) === reward,
      'Unofficial or interrupted trial for ' + entry.taskId);
    const dir = path.join(live,'kz');
    const journals = readdirSync(dir).filter(name => name.endsWith('.jsonl'));
    requireThat(journals.length === 1, 'Expected one task journal');
    const bytes = readFileSync(path.join(dir,journals[0]));
    const journalSha256 = sha(bytes);
    requireThat(entry.journalSha256 === journalSha256, 'Training journal checksum mismatch: ' + entry.taskId);
    const events = bytes.toString('utf8').trim().split(/\r?\n/).map(line => JSON.parse(line));
    requireThat(events[0]?.session && events.every(event => event.session === events[0].session),
      'Expected one training session');
    return {taskId:entry.taskId, trialId:result.id, reward, journalSha256, events};
  });
  return {split:'train', bootstrap:manifest.bootstrap, runs};
}

function key(revision, route) { return String(revision) + '/' + route; }

// A stall vote needs two linked observations on the preceding route, an
// actual changed route, and native observations on the new route. An active
// generation additionally needs the receipt for the graph it actually ran.
export function routeEpisodes(events) {
  const native = new Map(), calls = new Map(), observed = new Map(), dispatch = new Map();
  const episodes = [];
  for (const row of events) {
    const e = row.evidence;
    if ((row.event === 'outcome' || row.event === 'background_job_evidence') &&
        e?.complete === true && e.executed === true && !row.nativeError &&
        typeof e.callId === 'string' && typeof e.id === 'string' &&
        !e.nativeToolError && (!e.jobStage || e.jobStage === 'final') && (row.callId ?? row.originCallId) === e.callId)
      native.set(e.id, e);
    if (['delta2_workflow_executed','delta2_workflow_fallback'].includes(row.event))
      dispatch.set(key(row.revision,row.routeId), row);
  }
  let episode;
  for (const event of events) {
    if (event.event === 'semantic_route_action' && typeof event.callId === 'string' && typeof event.route_id === 'string')
      calls.set(event.callId,event.route_id);
    if (event.event === 'semantic_route_observation') {
      const receipt = native.get(event.evidence_id);
      if (!receipt || !event.complete || !calls.has(receipt.callId) || calls.get(receipt.callId) !== event.route_id ||
          event.callId && event.callId !== receipt.callId || observed.has(receipt.id)) continue;
      observed.set(receipt.id,event.route_id);
      if (episode?.route === event.route_id) {
        episode.count++;
        if (event.check_status === 'public_check_passed' && receipt.checkStatus === event.check_status)
          episode.passed = true;
      }
    }
    if (event.event === 'semantic_route_selected') {
      // A periodic retention is a new decision even if the chosen ID is unchanged.
      episode = null;
    }
    if (event.event !== 'semantic_route_switched') continue;
    const trigger = event.trigger?.kind;
    const grounded = event.from && Array.isArray(event.trigger?.evidence_ids) &&
      new Set(event.trigger.evidence_ids.filter(id => observed.get(id) === event.from)).size >= 2;
    if (episode?.route === event.from && grounded && workflowTriggers.includes(trigger) && trigger !== 'route_window')
      episode.restalled = true;
    episode = null;
    if (!grounded || event.source !== 'planner' || !workflowTriggers.includes(trigger) ||
        !['hypothesis','mechanism','target'].includes(event.contrast?.dimension)) continue;
    episode = {trigger, route:event.to, axis:event.contrast.dimension, count:0, restalled:false, passed:false,
      dispatch:dispatch.get(key(event.revision,event.to))};
    episodes.push(episode);
  }
  return episodes.filter(item => item.count > 0);
}

function parentInfo(parent) {
  checkWorkflow(parent);
  if (parent.stage === undefined) {
    requireThat(parent.id === seedWorkflow().id && Object.keys(parent).length === 2,
      'A bare graph may only represent the seed');
    return {generation:0, excludedTaskIds:[]};
  }
  requireThat(parent.stage === 'active' && Number.isSafeInteger(parent.generation) && parent.generation > 0 &&
    taskIds(parent.excludedTaskIds) && taskIds(parent.validationTaskIds) && parent.validationTaskIds.length > 0 &&
    taskIds(parent.trainingTaskIds) && parent.trainingTaskIds.length > 0 &&
    parent.validationTaskIds.every(id => !parent.trainingTaskIds.includes(id)) &&
    [...parent.validationTaskIds,...parent.trainingTaskIds].every(id => parent.excludedTaskIds.includes(id)),
    'Expected promoted active workflow with consumed training and validation IDs');
  const validation = new Set(parent.validationTaskIds);
  const candidateExclusions = parent.excludedTaskIds.filter(id => !validation.has(id));
  requireThat(parent.mutation && parent.proposalId === proposalDigest({...parent,excludedTaskIds:candidateExclusions}),
    'Active graph no longer matches its promoted candidate');
  return parent;
}

function proposalDigest(c) {
  return sha(JSON.stringify([c.parentId,c.id,c.generation,c.trainingTaskIds,c.excludedTaskIds,
    c.mutation.trigger,c.mutation.from,c.mutation.to]));
}

export function assertCandidate(parent,candidate) {
  const lineage = parentInfo(parent);
  checkWorkflow(candidate);
  requireThat(candidate.stage === 'candidate' && candidate.parentId === parent.id &&
    candidate.generation === lineage.generation + 1, 'Wrong candidate lineage');
  requireThat(taskIds(candidate.trainingTaskIds) && candidate.trainingTaskIds.length >= 2 &&
    candidate.trainingTaskIds.every(id => !lineage.excludedTaskIds.includes(id)) &&
    isDeepStrictEqual(candidate.excludedTaskIds,distinctSorted([...lineage.excludedTaskIds,...candidate.trainingTaskIds])),
    'Missing, overlapping or modified candidate task exclusions');
  const before = parent.workflow.branches, after = candidate.workflow.branches;
  const changed = workflowTriggers.filter(t => !isDeepStrictEqual(before[t] ?? schedules[0],after[t] ?? schedules[0]));
  requireThat(changed.length === 1, 'Expected one changed executable branch');
  const trigger = changed[0];
  requireThat(isDeepStrictEqual(candidate.mutation,{trigger, from:before[trigger] ?? schedules[0],
    to:after[trigger] ?? schedules[0]}) && candidate.proposalId === proposalDigest(candidate),
    'Mutation or proposal checksum mismatch');
  return candidate;
}

function collectVotes(parent, training, inherited) {
  const votes = new Map();
  const ids = new Set(inherited), trials = new Set(), journals = new Set();
  for (const run of training.runs) {
    requireThat(typeof run.taskId === 'string' && taskPattern.test(run.taskId) && !ids.has(run.taskId) &&
      typeof run.trialId === 'string' && run.trialId && !trials.has(run.trialId) &&
      typeof run.journalSha256 === 'string' && hashPattern.test(run.journalSha256) && !journals.has(run.journalSha256) &&
      Number.isFinite(run.reward) && run.reward >= 0 && run.reward <= 1 && Array.isArray(run.events),
      'Repeated, previously used or unverified training run');
    ids.add(run.taskId); trials.add(run.trialId); journals.add(run.journalSha256);
    const pins = run.events.filter(e => e.event === 'delta2_workflow_loaded');
    const historical = training.bootstrap === 'historical-hld';
    if (historical) requireThat(!pins.length && !run.events.some(e => e.event?.startsWith('delta2_')),
      'Historical bootstrap requires legacy journals');
    else requireThat(pins.length && pins.every(e => e.workflowId === parent.id && e.taskId === run.taskId && !e.validationId),
      'Training run must be pinned to its own task and proposed parent, outside held validation');
    for (const e of routeEpisodes(run.events)) {
      const nodes = parent.workflow.branches[e.trigger] ?? schedules[0];
      const receipt = e.dispatch;
      const bound = receipt?.workflowId === parent.id && receipt.trigger === e.trigger;
      const completed = historical || (bound && receipt.event === 'delta2_workflow_executed' &&
        isDeepStrictEqual(receipt.nodes,nodes));
      const fallback = bound && receipt.event === 'delta2_workflow_fallback' && nodes.length > 1 &&
        nodes.includes(receipt.node);
      if (!completed && !fallback) continue;
      if (!votes.has(e.trigger)) votes.set(e.trigger,new Map());
      const tasks = votes.get(e.trigger);
      if (!tasks.has(run.taskId)) tasks.set(run.taskId,{stalls:new Set(),success:false,fallback:false,proposalFailed:false});
      const observation = tasks.get(run.taskId);
      if (completed && e.restalled && !e.passed) observation.stalls.add(e.axis);
      if (run.reward === 1 && e.passed) {
        if (completed) observation.success = true;
        if (fallback) {
          observation.fallback = true;
          if (receipt.node === 'propose') observation.proposalFailed = true;
        }
      }
    }
  }
  return votes;
}

export function propose(parent,training) {
  const lineage = parentInfo(parent);
  requireThat(training?.split === 'train' && Array.isArray(training.runs) &&
    (training.bootstrap === undefined || training.bootstrap === 'historical-hld' && lineage.generation === 0),
    'Expected train split; historical bootstrapping is restricted to the seed');
  const votes = collectVotes(parent,training,lineage.excludedTaskIds);
  const options = [];
  for (const [trigger,byTask] of votes) {
    const rows = [...byTask.values()];
    const stalls = rows.filter(row => row.stalls.size && !row.success && !row.fallback);
    const successes = rows.filter(row => row.success).length;
    const redundant = rows.filter(row => row.fallback && !row.success && !row.stalls.size);
    const obsolete = redundant.length;
    const from = parent.workflow.branches[trigger] ?? schedules[0];
    const level = scheduleLevel(from);
    const support = stalls.length - successes - obsolete;
    if (level < 2 && stalls.length >= 2 && support > 0) {
      const diverse = new Set(stalls.flatMap(row => [...row.stalls])).size > 1;
      options.push({trigger,from,to:schedules[diverse ? 2 : level + 1],support});
    }
    const simplify = obsolete - successes - stalls.length;
    if (level > 0 && obsolete >= 2 && simplify > 0) {
      // compare consumes proposals, so removing a repeatedly broken proposal
      // stage must also remove its downstream consumer.
      const next = redundant.filter(row => row.proposalFailed).length >= 2 ? 0 : level - 1;
      options.push({trigger,from,to:schedules[next],support:simplify});
    }
  }
  options.sort((a,b) => b.support - a.support || a.trigger.localeCompare(b.trigger,'en'));
  requireThat(options.length, 'No supported workflow mutation across distinct training tasks');
  const {trigger,from,to} = options[0];
  const graph = makeWorkflow({version:1,branches:{...parent.workflow.branches,[trigger]:to}});
  const trainingTaskIds = distinctSorted(training.runs.map(r => r.taskId));
  const candidate = {...graph,stage:'candidate',parentId:parent.id,generation:lineage.generation + 1,
    mutation:{trigger,from,to},trainingTaskIds,excludedTaskIds:distinctSorted([...lineage.excludedTaskIds,...trainingTaskIds])};
  candidate.proposalId = proposalDigest(candidate);
  return assertCandidate(parent,candidate);
}
