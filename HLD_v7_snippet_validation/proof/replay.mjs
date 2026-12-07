import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import {gunzipSync} from 'node:zlib';
import {modules, treeDigest} from '../../HLD_v7_evidence_repair/verification/tree-digest.mjs';

const here = path => new URL(path, import.meta.url);
const reference = here('../../HLD_v7_evidence_repair/verification/');
const sha = value => createHash('sha256').update(value).digest('hex');
const lock = JSON.parse(await readFile(new URL('source-lock.json', reference)));
const detailed = await readFile(new URL('fixtures/goal-proofs.json', reference));
const corpus = await readFile(new URL('fixtures/archived-receipts.json.gz', reference));
const input = JSON.parse(detailed)['bn-fit-modify'];
const archived = JSON.parse(gunzipSync(corpus))['current/bn-fit-modify'];
assert.equal(input.kz_sha256, archived.sha256);

const rows = Object.values(input.rows).map(full => {
  const index = archived.rows.find(item => item.id === full.id);
  for (const key of ['tool', 'executed', 'complete', 'exitCode', 'before', 'after', 'key', 'checkStatus'])
    assert.deepEqual(index[key], full[key], full.id + ' ' + key);
  assert.equal(sha(full.stdout), index.rawHashes.stdout);
  assert.equal(sha(full.stderr), index.rawHashes.stderr);
  return {full, index};
});
assert.deepEqual(rows.map(({full}) => full.id), ['E60', 'E61', 'E62']);

async function replay(project, expectedDigest) {
  const root = here('../../' + project + '/src/');
  assert.equal(treeDigest(await modules(root)), expectedDigest);
  const {FullTask} = await import(new URL('full-task.mjs', root));
  const {Policy, actionKey} = await import(new URL('policy.mjs', root));
  const config = {semanticPlannerEnabled: true};
  const task = new FullTask(config);
  const policy = new Policy(config);
  const routeId = rows[0].index.semanticRoute;
  const route = {id:routeId, status:'active', executions:0, complete_observations:0,
    public_checks:0, evidence_ids_observed:[], memory_use:[], steps:[]};
  Object.assign(task.planner.state, {phase:'solving', active:routeId, routes:[route]});
  task.goals.define({subgoal_plan:Object.values(input.goals).map(g => g.definition)});
  for (const [id, goal] of Object.entries(input.goals))
    task.goals.state.items[id].revision = goal.revision;
  task.state.scope = rows[0].full.before;
  const decisions = [];
  for (const {full, index} of rows) {
    assert.equal(index.semanticRoute, routeId);
    task.state.evidenceNext = Number(full.id.slice(1));
    const call = {name:index.tool, callId:index.callId, arguments:full.arguments};
    assert.equal(actionKey(call), index.key);
    task.planner.dispatch(call);
    const {row, checks} = task.observe(call, full, full.before, full.after, full.dependenciesBefore,
      full.dependenciesAfter, policy, input.trial + '/' + full.id);
    const event = task.planner.drain().findLast(item => item.event === 'semantic_route_observation');
    assert.equal(event.evidence_id, full.id);
    assert.equal(event.check_status, 'unknown');
    assert.equal(event.task_success, null);
    const goalId = Object.keys(input.goals).find(id => input.goals[id].proof.evidence === full.id);
    assert.deepEqual(checks.filter(item => item.passed).map(item => item.id), [goalId]);
    const scopedProofs = event.goal_proofs ?? [];
    const expected = input.goals[goalId];
    assert.deepEqual(scopedProofs, project === 'HLD_v7_paired_repair' ? [] : [{
      goal_id:goalId, revision:expected.revision, evidence_id:full.id, targets:expected.proof.dependencies
    }]);
    decisions.push({receipt:row.id, registeredGoal:goalId, localCheckPassed:true,
      plannerRoute:event.route_id, plannerProofs:scopedProofs,
      productCheckStatus:event.check_status, officialSuccess:event.task_success});
  }
  // One independent counterfactual after the real sequence: lose only the first target's fingerprint.
  const changed = {...rows.at(-1).full.dependenciesAfter, 'learned_dag.csv':'missing'};
  task.goals.sync(changed);
  const invalidation = Object.fromEntries(Object.entries(task.goals.state.items).map(([id, value]) => [
    id, {status:value.status, reason:value.reason, hasProof:value.proof !== null}
  ]));
  assert.ok(Object.values(invalidation).every(goal => !goal.hasProof));
  return {sourceTree:expectedDigest, decisions, syntheticLossOfPrerequisite:invalidation};
}

const result = {
  trial:input.trial, trajectorySha256:input.kz_sha256, checkpointSha256:input.checkpoint_sha256,
  inputDigests:{detailed:sha(detailed), indexedCorpus:sha(corpus)},
  provenance:'Original native arguments, streams, exit statuses, artifact fingerprints and goal definitions from the archived checkpoint. Route ID and evidence rows cross-checked against the trajectory index. Minimal replay route uses reset counters. No historical shell command executed.',
  clip:rows.map(({full, index}) => ({evidence:full.id, route:index.semanticRoute, nativeArguments:full.arguments,
    stdout:full.stdout, stderr:full.stderr, exitCode:full.exitCode, streamDigests:index.rawHashes})),
  parent:await replay('HLD_v7_paired_repair', lock.parent),
  candidate:await replay('HLD_v7_evidence_repair', lock.candidate),
  coverageLimit:'The registered E60 verification only tests column labels, six rows and that no row has U as child. Its declared goal also asks for DAG structure and the direction rule. Neither historical grades nor model decisions are inferred from these local checks.',
  syntheticCoverageWitness:(() => {
    const columns = ['to', 'from'];
    const example = Array.from({length:6}, () => ({to:'A', from:'U'}));
    const passesRecordedPredicates = columns.join(',') === 'to,from' && example.length === 6 && example.every(e => e.to !== 'U');
    const distinctEdges = new Set(example.map(e => JSON.stringify([e.from, e.to]))).size;
    assert.equal(passesRecordedPredicates, true);
    assert.equal(distinctEdges, 1);
    return {description:'Six identical U->A rows, synthetic data; JS evaluates the three E60 predicates only.',passesRecordedPredicates, distinctEdges};
  })(),
  modelCalls:0, shellCallsFromTrace:0, officialGraderRuns:0
};
await writeFile(here('receipt.json'), JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify({trial:result.trial,
  proofsObservedByParent:result.parent.decisions.flatMap(x => x.plannerProofs).length,
  proofsObservedByCandidate:result.candidate.decisions.flatMap(x => x.plannerProofs).length,
  postMutation:result.candidate.syntheticLossOfPrerequisite,
  coverageWitness:result.syntheticCoverageWitness}));
