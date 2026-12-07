import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync, writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {FullTask as Candidate} from '../../HLD_v7_evidence_repair/src/full-task.mjs';
import {FullTask as Parent} from '../../HLD_v7_paired_repair/src/full-task.mjs';
import {actionKey} from '../../HLD_v7_evidence_repair/src/policy.mjs';
import {receiptSignature} from '../../HLD_v7_evidence_repair/src/route-receipts.mjs';

const local = name => new URL(name, import.meta.url);
const fixtures = local('../../HLD_v7_evidence_repair/verification/fixtures/');
const load = name => JSON.parse(gunzipSync(readFileSync(new URL(name + '.json.gz', fixtures))));
const key = 'current/raman-fitting';
const receipts = load('archived-receipts')[key];
const actions = load('archived-repeat-arguments').trials[key];
const journalHash = '60b36f1e4dbfebc4f11b30d30649bb458697d926081ffc202d7c252c06479705';
const hash = bytes => createHash('sha256').update(bytes).digest('hex');
assert.equal(receipts.sha256,journalHash);
assert.equal(actions.sha256,journalHash);

// Optional re-export. Verify both the complete journal and its receipt order.
if (process.argv[2]) {
  const source = readFileSync(process.argv[2]);
  assert.equal(hash(source),journalHash);
  const reviews = [];
  let count = 0;
  for (const line of source.toString().trimEnd().split('\n')) {
    const e = JSON.parse(line);
    if (e.event === 'outcome' || e.event === 'background_job_evidence') {
      assert.equal(e.evidence?.id, receipts.rows[count++].id);
    }
    if (e.event !== 'monitor_review') continue;
    const {verdict,reason,next_check,evidence_ids,control_ids = []} = e.review;
    assert.equal(control_ids.length,0);
    reviews.push({after_count:count, time:e.time, clock:e.recovery_clock, host_seq:e.hostSeq,
      lane:e.lane, supplied_ids:e.supplied_ids, review:{verdict,reason,next_check,evidence_ids,control_ids}});
  }
  assert.equal(count,receipts.rows.length);
  writeFileSync(local('original-reviews.json'), JSON.stringify({journalHash,reviews},null,2)+'\n');
}
const excerpt = JSON.parse(readFileSync(local('original-reviews.json')));
assert.equal(excerpt.journalHash,journalHash);
assert.equal(excerpt.reviews.length,6);
const reviews = new Map(excerpt.reviews.map(r => [r.after_count,r]));
assert.equal(reviews.size,6);

function replay(Task) {
  const task = new Task({workspace:'/app',semanticPlannerEnabled:true,explorationEnabled:true});
  const planner = task.planner;
  const judgments = [], timeline = [], seen = {};
  let consecutive = 0, priorSig = null;
  for (const [index,source] of receipts.rows.entries()) {
    const row = structuredClone(source);
    const step = actions.rows[row.id];
    if (step?.arguments) row.arguments = step.arguments;
    const sig = receiptSignature(row);
    consecutive = sig ? (sig === priorSig ? consecutive + 1 : 1) : 0;
    priorSig = sig;
    if (row.id) seen[row.id] = row;
    // Reconstruct recorded route selections. Stub fields concern only historical
    // route descriptions; no proposal is generated or run by the replay.
    const active = step?.active ?? row.semanticRoute;
    if (active && planner.state.active !== active) {
      if (!planner.state.routes.some(r => r.id === active))
        planner.state.routes.push({id:active,steps:[],status:'ready',executions:0,
          complete_observations:0, public_checks:0, evidence_ids_observed:[]});
      planner.select(active,index,{reason:'restore recorded route'});
    }
    const inClip = /^E(3[1-9]|4[0-3])$/.test(row.id);
    if (inClip && row.tool === 'bash') assert.ok(step?.arguments);
    if (consecutive >= 6) assert.ok(step?.arguments,'missing arguments in a repeated receipt window');
    let gate = null;
    if (row.id && !row.callId.startsWith('kz-critic-') && !row.callId.startsWith('kz-rollback-')) {
      const call = {name:row.tool,arguments:row.arguments ?? {},callId:row.callId};
      if (inClip && row.tool === 'bash') assert.equal(actionKey(call),row.key);
      if (inClip && row.tool === 'bash') gate = planner.before(call,row.before,step.obligation);
      planner.dispatch(call);
    }
    planner.observe(row,step?.obligation ?? null);
    task.state.scope = row.after;
    task.state.evidence = seen;
    const events = planner.drain();
    if (inClip) timeline.push({id:row.id,route:active,tracked_equal_count:consecutive,
      plateau:events.some(e=>e.event==='semantic_receipt_plateau'),gate:gate?.reason??null,
      status:planner.state.handoff?.status??null});
    const excerpt = reviews.get(index+1);
    if (!excerpt) continue;
    const supplied = Object.fromEntries(excerpt.supplied_ids.map(id => {
      assert.ok(seen[id],id); return [id,seen[id]];
    }));
    // No new memory entries are proposed in this diagnostic. The classification
    // uses the exact historical fields and runs before optional memory handling.
    task.acceptMonitor({...excerpt.review,memories:[]}, supplied);
    assert.ok(consecutive<6,'A review inside a plateau would require its full goal and proof state');
    judgments.push({after:row.id,clock:excerpt.clock,original:excerpt.review.verdict,
      applied:task.state.monitor.verdict,identical_in_a_row:consecutive,
      evidence_ids:excerpt.review.evidence_ids});
  }
  return {judgments,timeline};
}
const parent = replay(Parent), candidate = replay(Candidate);
assert.deepEqual(candidate.judgments.map(r=>r.after), ['E7','E27','E51','E72','E95','E116']);
assert.deepEqual(candidate.judgments.map(r=>r.applied),parent.judgments.map(r=>r.applied));
assert.ok(candidate.judgments.every(r=>r.applied==='progress'));
assert.deepEqual(candidate.timeline.filter(r=>r.plateau).map(r=>r.id),['E36']);
assert.equal(candidate.timeline.find(r=>r.id==='E42').tracked_equal_count,12);
const result = {source_journal_sha256:journalHash, historical_score:actions.score,parent,candidate,
  scope:'Isolated fixed-history acceptance of all six original Monitor verdicts and original route-action gate around the E31–E42 Raman fitting plateau. Memory writes excluded; no generated Planner/Solver decisions, native command execution, or grading. Observations after a gate are the recorded original branch. Exact Bash arguments restored for the repeated window. E43 is an archived native write. Other rows retain archived equality features; no missing public subgoal or local proof is inferred.'};
writeFileSync(local('results.json'),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({checks:candidate.judgments,first_plateau:'E36',
  candidate_gates:candidate.timeline.filter(r=>r.gate),parent_gates:parent.timeline.filter(r=>r.gate)}));
