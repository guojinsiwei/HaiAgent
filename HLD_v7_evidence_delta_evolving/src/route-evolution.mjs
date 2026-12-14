import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';

// Historical text never becomes an instruction. The evolving parameter is
// which semantic axis to examine at a particular kind of planning decision.
const advice = {
  hypothesis: 'Compare alternative causal explanations. Identify a cheap observation that would distinguish them.',
  mechanism: 'Compare different implementation approaches. State which observed obstacle a different approach would remove.',
  target: 'Check whether the failure originates at a different boundary. Name the observation that would locate it.'
};
const axes = Object.keys(advice);
const stallTriggers = new Set(['monitor_stalled', 'failed_check_loop', 'repeated_observation_loop',
  'repeated_failure_family', 'completion_review_stalled']);
const triggers = new Set([...stallTriggers, 'route_window']);
const sha = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
const idPattern = /^[0-9a-f]{64}$/;
const taskPattern = /^[A-Za-z0-9][A-Za-z0-9_.:/-]{0,255}$/;
const usable = row => row?.complete === true && row.executed === true && !row.nativeToolError &&
  (!row.jobStage || row.jobStage === 'final');

export function createPolicy({parentId = null, excludedTaskIds, rules, stage = 'candidate'}) {
  if (!['candidate','active'].includes(stage) || (parentId !== null && !idPattern.test(parentId)))
    throw new Error('Invalid route policy lineage or stage');
  if (!Array.isArray(excludedTaskIds) || excludedTaskIds.some(id => typeof id !== 'string' || !taskPattern.test(id)))
    throw new Error('Invalid training task identifier');
  if (!Array.isArray(rules) || rules.length > triggers.size ||
      rules.some(rule => !triggers.has(rule?.trigger) || !axes.includes(rule.axis)) ||
      new Set(rules.map(rule => rule.trigger)).size !== rules.length)
    throw new Error('Invalid trigger or semantic axis');
  const body = {schema:1, parentId, stage, excludedTaskIds:[...new Set(excludedTaskIds)].sort(),
    rules:rules.map(({trigger,axis}) => ({trigger,axis})).sort((a,b) => a.trigger.localeCompare(b.trigger))};
  return {...body,id:sha(body)};
}

export function loadRoutePolicy(path) {
  const input = JSON.parse(readFileSync(path, 'utf8'));
  const policy = createPolicy(input);
  if (input.schema !== 1 || input.id !== policy.id) throw new Error('Route policy checksum mismatch');
  return policy;
}

function supported(trigger, evidence, route) {
  if (!triggers.has(trigger?.kind) || !Array.isArray(trigger.evidence_ids)) return false;
  const ids = new Set(trigger.evidence_ids);
  let count = 0;
  for (const id of ids) {
    const row = evidence[id];
    if (/^E\d+$/.test(id) && usable(row) && (!route || row.semanticRoute === route)) count++;
  }
  return count >= 2;
}

export function selectRouteHint(policy, {trigger, evidence, routes}) {
  const active = routes?.find(r => r.status === 'active');
  if (!active || !supported(trigger,evidence,active.id)) return null;
  const rule = policy.rules.find(r => r.trigger === trigger.kind);
  if (!rule) return null;
  return {id:policy.id.slice(0,12) + '/' + rule.trigger, preferred_axis:rule.axis,
    advice:advice[rule.axis] + ' Treat this as a suggestion; use current evidence to retain or reject it.'};
}

// Only join completed observations with native execution receipts and their
// route-bound actions. R IDs, partial output and verdict prose carry no votes.
export function extractEpisodes(events) {
  const evidence = Object.create(null), actions = new Map(), episodes = [];
  let current = null;
  // Within a single host commit the outcome and route event may be serialized
  // in either order. Keep receipts indexed but expose them to a trigger only
  // once its corresponding semantic observation is reached.
  const native = new Map();
  for (const event of events) {
    if (event.event === 'outcome' && usable(event.evidence) && event.callId === event.evidence.callId)
      native.set(event.evidence.id,event.evidence);
  }
  for (const event of events) {
    if (event.event === 'semantic_route_action') {
      actions.set(event.callId,event.route_id);
    } else if (event.event === 'semantic_route_observation') {
      const row = native.get(event.evidence_id);
      if (!row || !event.complete || actions.get(row.callId) !== event.route_id) continue;
      evidence[row.id] = {...row,semanticRoute:event.route_id};
      if (current?.routeId === event.route_id) {
        current.observations++;
        if (row.checkStatus === 'public_check_passed' && event.check_status === row.checkStatus)
          current.passedCheck = true;
      }
    } else if (event.event === 'semantic_route_switched') {
      const grounded = supported(event.trigger,evidence,event.from);
      if (current && event.from === current.routeId && grounded && stallTriggers.has(event.trigger.kind))
        current.restalled = true;
      current = null;
      if (event.source !== 'planner' || !grounded || !axes.includes(event.contrast?.dimension)) continue;
      current = {trigger:event.trigger.kind,axis:event.contrast.dimension,routeId:event.to,
        passedCheck:false,restalled:false,observations:0};
      episodes.push(current);
    }
  }
  return episodes.filter(e => e.observations > 0);
}

// Each task gets at most one vote per (trigger, axis). Failed attempts can
// motivate a bounded mutation even when the archive contains no passing probes.
export function proposePolicy(runs,parent = null) {
  if (!runs.length || (parent && parent.stage !== 'active')) throw new Error('Expected training runs and an active parent');
  const used = new Set(parent?.excludedTaskIds ?? []);
  const votes = new Map(), stalledTasks = new Map();
  for (const {taskId,events,reward} of runs) {
    if (used.has(taskId) || ![0,1].includes(reward)) throw new Error('Duplicate, previously used, or unscored training task: ' + taskId);
    used.add(taskId);
    const positives = new Set(), negatives = new Set();
    for (const e of extractEpisodes(events)) {
      const key = e.trigger + '/' + e.axis;
      if (reward === 1 && e.passedCheck) positives.add(key);
      // Even a solved task can contain a locally failed switch. Positive and
      // negative examples from the same task cancel instead of order deciding.
      if (!e.passedCheck && e.restalled && stallTriggers.has(e.trigger)) negatives.add(key);
    }
    for (const key of new Set([...positives,...negatives])) {
      const value = Number(positives.has(key)) - Number(negatives.has(key));
      votes.set(key,(votes.get(key) ?? 0) + value);
      if (value < 0) {
        const trigger = key.split('/')[0];
        if (!stalledTasks.has(trigger)) stalledTasks.set(trigger,new Set());
        stalledTasks.get(trigger).add(taskId);
      }
    }
  }
  const rules = new Map((parent?.rules ?? []).map(r => [r.trigger,r.axis]));
  for (const trigger of triggers) {
    const score = a => votes.get(trigger + '/' + a) ?? 0;
    const ranked = [...axes].sort((a,b) => score(b)-score(a));
    if (score(ranked[0]) >= 2 && score(ranked[0]) > score(ranked[1])) rules.set(trigger,ranked[0]);
    else if (stalledTasks.get(trigger)?.size >= 2 && score(ranked[0]) >= 0 &&
        (score(ranked.at(-1)) <= -2 || score(ranked[1]) < 0)) {
      // This alternative is a trial hypothesis, not a verified recovery.
      const current = rules.get(trigger);
      if (!current || score(current) < 0) rules.set(trigger,ranked[0]);
    }
  }
  return createPolicy({parentId:parent?.id ?? null, excludedTaskIds:[...used],
    rules:[...rules].map(([trigger,axis]) => ({trigger,axis}))});
}
