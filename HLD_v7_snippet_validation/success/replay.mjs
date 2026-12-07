import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync, writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {actionKey} from '../../HLD_v7_evidence_repair/src/policy.mjs';
import {comparisonFamily, receiptSignature} from '../../HLD_v7_evidence_repair/src/route-receipts.mjs';
import {SemanticPlanner} from '../../HLD_v7_evidence_repair/src/semantic-planner.mjs';
import {modules, treeDigest} from '../../HLD_v7_evidence_repair/verification/tree-digest.mjs';

const project = new URL('../../HLD_v7_evidence_repair/', import.meta.url);
const sha = data => createHash('sha256').update(data).digest('hex');
const checks = JSON.parse(readFileSync(new URL('verification/offline-checks.json', project)));
const candidate = treeDigest(await modules(new URL('src/', project)));
assert.equal(candidate, checks.candidate);
const digests = {};
function readFixture(name) {
  const bytes = readFileSync(new URL('verification/fixtures/' + name, project));
  digests[name] = sha(bytes);
  assert.equal(digests[name], checks.fixture_hashes[name]);
  return JSON.parse(gunzipSync(bytes));
}
const args = readFixture('archived-repeat-arguments.json.gz').trials;
const receipts = readFixture('archived-receipts.json.gz');
function replay(trial, first, last, reason) {
  const src = args[trial];
  assert.equal(src.sha256, receipts[trial].sha256);
  assert.equal(src.score, 1);
  const p = new SemanticPlanner({semanticPlannerEnabled:true, explorationEnabled:true, semanticReconnaissanceSteps:6, semanticMaxRoutes:12});
  const visible = {}, turns = [];
  for (let i = first; i <= last; i++) {
    const id = 'E' + i;
    const data = src.rows[id];
    const row = {...receipts[trial].rows.find(r => r.id === id), arguments:data.arguments};
    const call = {name:row.tool, callId:row.callId, arguments:data.arguments};
    assert.equal(row.tool, 'bash');
    assert.equal(actionKey(call), row.key);
    if (data.active !== p.state.active) {
      if (!p.state.routes.some(r => r.id === data.active))
        p.state.routes.push({id:data.active,steps:['recorded route'],status:'ready',executions:0,complete_observations:0,public_checks:0,evidence_ids_observed:[]});
      p.select(data.active, i, {reason:'archived route selection'});
    }
    for (const [verdict, ids, route] of data.monitor) {
      if (route === p.state.active && ids.length && ids.every(e => visible[e]))
        p.monitor({verdict,evidence_ids:ids,reason:'archived verdict',next_check:'review independent evidence'},visible,data.obligation);
    }
    const turn = {id,route:data.active,action_key:row.key,receipt_signature:receiptSignature(row),family:comparisonFamily(row.arguments)};
    const decision = p.before(call, row.before, data.obligation);
    turn.first_response = decision ? decision.reason : 'admit';
    if (decision) {
      assert.equal(decision.reason, 'route_check_repeated');
      turn.citations = decision.evidence_ids;
      if (decision.instruction.includes('kz_strategy')) {
        const proposal = {tool:'bash',arguments:data.arguments,strategy_adjustment:reason,evidence_ids:[]};
        assert.equal(p.before(call,row.before,data.obligation,proposal)?.allowed, false);
        proposal.evidence_ids = [decision.evidence_ids.at(-1)];
        assert.equal(p.before(call,row.before,data.obligation,proposal), null);
        turn.resume = 'test justification rejected without citation and accepted with ' + proposal.evidence_ids[0];
      } else {
        assert.equal(p.before(call,row.before,data.obligation), null);
        turn.resume = 'immediate identical resubmission accepted';
      }
    }
    p.dispatch(call);
    p.observe(row,data.obligation);
    visible[id] = row;
    turn.run_count = p.state.receiptWindow?.count ?? 0;
    turn.same_family_count = p.state.receiptWindow?.family_count ?? 0;
    const events = p.drain();
    turn.generic_plateau = events.some(e => e.event === 'semantic_receipt_plateau');
    if (events.some(e=>e.event === 'semantic_repeat_retry_observed'))
      turn.justified_remaining = events.find(e=>e.event === 'semantic_repeat_retry_observed').remaining;
    turns.push(turn);
  }
  return {trial,journal_sha256:src.sha256,historical_score:src.score,turns};
}
const cobol = replay('parent/cobol-modernization',41,86);
const repeated = cobol.turns.slice(0,-1);
const commands = repeated.map(t => args[cobol.trial].rows[t.id].arguments.command);
const names = commands.map(c => [...new Set(c.match(/\bamt\d+\b/g))]);
assert.deepEqual(names, commands.map((_,i) => ['amt' + (13 + i)]));
const templates = commands.map(c => c.replace(/\bamt\d+\b/g, 'ARCHIVED_WORK_DIR'));
assert.equal(new Set(templates).size, 1);
assert.equal(new Set(repeated.map(t => t.receipt_signature)).size, 1);
assert.equal(new Set(repeated.map(t => t.family)).size, 45);
assert.deepEqual(cobol.turns.filter(t => t.generic_plateau).map(t => t.id), ['E46']);
assert.ok(cobol.turns.every(t => t.first_response === 'admit'));
assert.notEqual(cobol.turns.at(-1).receipt_signature, repeated[0].receipt_signature);
assert.ok(args[cobol.trial].rows.E86.arguments.command.includes('python3 program.py'));
cobol.diagnostic = {constant_command_templates_after_replacing_actual_scratch_dir:1,distinct_dirs:45,distinct_production_families:45,same_output_and_tracked_scope:45,generic_review:['E46'],repeat_gate_interventions:[],new_comparison:'E86 compares COBOL and Python outputs and produces a different receipt'};
const asyncTest = replay('v7/cancel-async-tasks',26,40,'Check reproducibility of cancellation cleanup at the recorded asynchronous timing.');
assert.deepEqual(asyncTest.turns.filter(t=>t.generic_plateau).map(t=>t.id), ['E31']);
assert.deepEqual(asyncTest.turns.filter(t=>t.first_response !== 'admit').map(t=>t.id), ['E33','E38']);
assert.deepEqual(asyncTest.turns.slice(-3).map(t=>t.justified_remaining),[5,4,3]);
const results = {candidate,fixture_sha256:digests,scope:'Two archived successful task slices. Real tool arguments, stable action keys, archived route IDs and output/workspace digests. Local SemanticPlanner.before/dispatch/observe only. Replay starts at each window boundary. Only archive Monitor verdicts with in-slice visible citations on the current recorded route are eligible. Model text for the E38 justification is supplied by the test. Routes and later outcomes are fixed to history. No commands or models run and no new task scores.',cases:[cobol,asyncTest]};
writeFileSync(new URL('results.json',import.meta.url),JSON.stringify(results,null,2)+'\n');
console.log('Passed 46 COBOL and 15 async proposal/receipt checks.');
