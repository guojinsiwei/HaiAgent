// Offline pre-decision replay of unmodified historical HLD journal records.
// Neither official labels nor observations after a decision are planner inputs.
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {readTrainingRun} from '../evolution/cli.mjs';
import {extractEpisodes,proposePolicy,selectRouteHint} from '../src/route-evolution.mjs';

function load(split) {
  const manifest = new URL('./historical-' + split + '.json', import.meta.url);
  const base = fileURLToPath(new URL('./', manifest));
  const entries = JSON.parse(readFileSync(manifest, 'utf8'));
  assert.equal(entries.split, split);
  return entries.runs.map(entry => {
    const run = readTrainingRun(entry,base);
    assert.equal(run.journalSha256,entry.journalSha256);
    return run;
  });
}
function replay({events},policy) {
  const evidence = Object.create(null);
  let decisions = 0, hits = 0, active = null;
  for (const event of events) {
    if (event.event === 'outcome' && event.evidence?.id) evidence[event.evidence.id] = event.evidence;
    if (event.event === 'semantic_replan_queued') active = event.active;
    if (event.event !== 'semantic_planner_started') continue;
    decisions++;
    const routes = active ? [{id:active,status:'active'}] : [];
    if (selectRouteHint(policy,{trigger:event.trigger,routes,evidence})) hits++;
  }
  return {decisions,hits};
}
const train = load('train');
const heldOut = load('replay');
assert.equal(new Set([...train,...heldOut].map(r => r.taskId)).size, train.length + heldOut.length);
const policy = proposePolicy(train);
const count = r => {
  const episodes = extractEpisodes(r.events);
  return {taskId:r.taskId,officialReward:r.reward,journalSha256:r.journalSha256,
    episodes:episodes.length,passedChecks:episodes.filter(e => e.passedCheck).length,
    restalled:episodes.filter(e => e.restalled).length};
};
const report = {schema:1, candidateId:policy.id,rules:policy.rules, train:train.map(count),
  heldOut:heldOut.map(r => ({...count(r),...replay(r,policy)}))};
console.log(JSON.stringify(report,null,2));
