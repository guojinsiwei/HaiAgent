import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync, writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {SemanticPlanner as Parent} from '../../HLD_v7_paired_repair/src/semantic-planner.mjs';
import {SemanticPlanner as Candidate} from '../../HLD_v7_evidence_repair/src/semantic-planner.mjs';
import {advanceReceiptWindow} from '../../HLD_v7_evidence_repair/src/route-receipts.mjs';
import {treeDigest, modules} from '../../HLD_v7_evidence_repair/verification/tree-digest.mjs';

const url = name => new URL(name, import.meta.url);
const bytes = name => readFileSync(url(name));
const hash = value => createHash('sha256').update(value).digest('hex');
const previous = '../../HLD_v7_paired_round/verification/';
const verification = '../../HLD_v7_evidence_repair/verification/';
const lock = JSON.parse(bytes(verification+'source-lock.json'));
const checks = JSON.parse(bytes(verification+'offline-checks.json'));
const digest = async root => treeDigest(await modules(url(root+'/src/')));
assert.equal(await digest('../../HLD_v7_paired_repair'),lock.parent);
assert.equal(await digest('../../HLD_v7_evidence_repair'),lock.candidate);
function fixture(name) {
  const packed = bytes(verification+'fixtures/'+name);
  assert.equal(hash(packed),checks.fixture_hashes[name]);
  return JSON.parse(gunzipSync(packed));
}
const failures = JSON.parse(bytes(previous+'monitor-failed-traces.json'));
const archive = fixture('archived-receipts.json.gz');
const alarms = fixture('archived-monitor.json.gz');
const report = {
  parent:lock.parent, candidate:lock.candidate, origin:failures.source_root,
  review_excerpt_sha256:hash(bytes(previous+'monitor-failed-traces.json')),
  receipt_fixture_sha256:checks.fixture_hashes['archived-receipts.json.gz'],
  alarm_fixture_sha256:checks.fixture_hashes['archived-monitor.json.gz'],
  protocol:'At every recorded stalled alarm in two official failures, reset both planners with its original active route and route tail. Give both the same completed receipt prefix and the matching historical reason/check excerpts (archival limits 170/220 characters). Unknown goal revision and proofs are unset. Inspect public planner view. In accepted alarms with a same-route next original receipt, dispatch its ID without invoking the archived command and observe its actual output hashes. Does not carry counterfactual solver state across alarms.',
  paid_requests:0, historical_commands_executed:0, trials:{}
};
for (const task of ['path-tracing','write-compressor']) {
  const source = failures.cases[task];
  const name = 'current/'+task;
  assert.equal(archive[name].sha256,source.kz_sha256);
  assert.equal(String(source.official_reward),'0');
  const records = source.monitors.filter(x=>x.verdict==='stalled');
  assert.equal(records.length,alarms[name].length);
  const trial = {journal:source.kz, journal_sha256:source.kz_sha256, historical_reward:0,
    accepted:{parent:0,candidate:0}, next_still_repeated:0, alarms:[]};
  for (const alarm of alarms[name]) {
    const matches = records.filter(r=>r.route===alarm.active && JSON.stringify(r.cited)===JSON.stringify(alarm.evidence_ids));
    assert.equal(matches.length,1);
    const historical = matches[0];
    const rows = archive[name].rows.slice(0,alarm.at);
    const latest = rows.at(-1);
    const evidence = Object.fromEntries(rows.filter(r=>r.id).map(r=>[r.id,r]));
    const review = {verdict:historical.verdict, reason:historical.reason, next_check:historical.next_check, evidence_ids:historical.cited};
    const window = rows.reduce((prior,row)=>advanceReceiptWindow(prior,row),null);
    const cited = alarm.evidence_ids.map(id=>evidence[id]);
    const snippet = {clock:historical.clock, at_receipt:latest.id, active_route:alarm.active,
      original_reason_excerpt:review.reason,original_next_check_excerpt:review.next_check,cited:review.evidence_ids,
      cited_outside_active_route:cited.filter(r=>r.semanticRoute!==alarm.active).map(r=>r.id),
      consecutive_equal:window?.count??0, outside_last_12_equal:review.evidence_ids.filter(id=>!window?.ids.includes(id)),
      equal_workspace_for_citations:cited.every(r=>r.before===latest.after&&r.after===latest.after),accepted:{}};
    for (const [version,Planner] of Object.entries({parent:Parent,candidate:Candidate})) {
      const planner = new Planner({semanticPlannerEnabled:true,explorationEnabled:true});
      const route = {id:alarm.active,steps:[],evidence_ids_observed:[...alarm.tail],executions:0,complete_observations:0,public_checks:0};
      Object.assign(planner.state,{active:route.id,routes:[route],phase:'solving'});
      if (Planner===Candidate) planner.state.receiptWindow=window;
      planner.monitor(review,evidence);
      const view=planner.view();
      const accepted = view.pending?.kind==='monitor_stalled';
      snippet.accepted[version]=accepted;
      if (!accepted) continue;
      trial.accepted[version]++;
      if (Planner===Parent) continue;
      assert.equal(view.pending.handoff.reason,review.reason);
      assert.equal(view.route_check.next_check,review.next_check);
      assert.deepEqual(view.route_check.evidence_ids,alarm.evidence_ids.slice(-8));
      snippet.handoff_citations=view.route_check.evidence_ids;
      const next = archive[name].rows[alarm.at];
      if (!next || next.semanticRoute!==route.id || next.tool!=='bash' || !next.complete || !next.executed || next.jobStage) continue;
      // Use original binding, scope and hashes. No new action or route is generated.
      planner.dispatch({name:next.tool,callId:next.callId,arguments:{}});
      planner.observe({...next});
      const followup=planner.drain().find(event=>event.event==='semantic_route_followup' && event.evidence_id===next.id);
      if (!followup) continue;
      snippet.fixed_next={id:next.id,status:followup.status,task_success:followup.task_success};
      if (followup.status==='repeated_receipt') trial.next_still_repeated++;
    }
    trial.alarms.push(snippet);
  }
  report.trials[task]=trial;
}
const output=JSON.stringify(report,null,2)+'\n';
if(process.argv.includes('--write')) writeFileSync(url('./results.json'),output);
else process.stdout.write(output);
