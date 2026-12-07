// Replay the added recovery hook at its actual admission and observation seams.
// No native command or model is run. A historical refusal has no outcome.
import assert from 'node:assert/strict';
import {readFileSync, writeFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import {createHash} from 'node:crypto';
import {beforeOutcome, observeOutcome} from '../src/outcome-recovery.mjs';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const fixture = readFileSync(new URL('./paired-receipts.json.gz', import.meta.url));
const manifest = JSON.parse(gunzipSync(fixture));
const rows = [];
for (const trial of manifest.trials) {
  const state = {};
  const nativeCalls = new Map(trial.calls.map(c => [c.callId, {
    name: c.tool, arguments: c.input, callId: c.callId,
  }]));
  assert.equal(nativeCalls.size, trial.calls.length, 'Ambiguous native call IDs');
  const checked = new Set(), rejected = new Set(), skippedEvidence = [];
  const events = [...trial.events].sort((a,b) => a.commitSeq-b.commitSeq || a.eventIndex-b.eventIndex);
  const evidence = new Map(events.filter(e=>e.event==='outcome').map(e=>[e.callId,e.evidence]));
  const counts = {previous_repeat_refusals:0, rematched_previous_repeat_refusals:0,
    historical_native_receipts:0, outcomes_offered_to_new_hook:0, changed_scope:0, changed_scope_blocked:0,
    public_passes:0, public_passes_blocked:0, writes_or_edits:0, writes_or_edits_blocked:0};
  const notices = [], denials = [];
  function admit(callId, call, scope, event) {
    if (checked.has(callId)) return;
    checked.add(callId);
    const decision = beforeOutcome(state,call,scope);
    if (!decision) return;
    rejected.add(callId);
    assert.equal(decision.reason,'unchanged_result_retry');
    assert.equal(decision.executed,false);
    denials.push({line:event.line,callId,receipt_id:evidence.get(callId)?.id??null,
      recorded_outcome:evidence.has(callId),historical_reason:event.reason??null,
      reason:decision.reason,evidence_ids:decision.evidence_ids??decision.evidence?.evidence_ids??[]});
  }
  for (const event of events) {
    const {callId} = event;
    if (event.event==='gate') {
      const originalRepeat = event.reason==='repeated_observation_without_progress';
      if (originalRepeat) counts.previous_repeat_refusals++;
      const row = evidence.get(callId);
      const call = nativeCalls.get(callId) ?? (row && {name:row.tool,arguments:row.arguments,callId});
      if (call) {
        admit(callId,call,event.scope,event);
        if (originalRepeat) counts.rematched_previous_repeat_refusals++;
      }
    }
    if (event.event!=='outcome') continue;
    const row = event.evidence;
    if (!row.executed) continue;
    counts.historical_native_receipts++;
    // Internal V7 checks can have receipts without appearing in DSH tool_call.
    const call = nativeCalls.get(callId) ?? {name:row.tool,arguments:row.arguments,callId};
    admit(callId,call,row.before,event);
    const blocked = rejected.has(callId);
    const changed = row.before?.startsWith('sha256:') && row.after?.startsWith('sha256:') && row.before!==row.after;
    const passed = row.checkStatus==='public_check_passed' || row.taskSuccess===true;
    for (const [key,yes] of [['changed_scope',changed],['public_passes',passed],
                              ['writes_or_edits',['write','edit'].includes(row.tool)]]) {
      if (yes) {counts[key]++; if (blocked) counts[key+'_blocked']++;}
    }
    if (blocked) {skippedEvidence.push(row.id); continue;}
    counts.outcomes_offered_to_new_hook++;
    const notice = observeOutcome(state,row,{passed});
    if (notice) notices.push({at:row.id,text:notice.text,evidence_ids:notice.evidence_ids,line:event.line});
  }
  rows.push({task:trial.task,arm:trial.arm,official_historical_reward:trial.reward,
    source:trial.trial,counts,notices,denials,skipped_evidence:skippedEvidence});
}

const get = (task,arm) => rows.find(r=>r.task===task&&r.arm===arm);
const wal = get('db-wal-recovery','hld-new');
const distribution = get('distribution-search','hld-new');
const walEvents = manifest.trials.find(t=>t.task===wal.task&&t.arm===wal.arm).events;
const loop = walEvents.filter(e=>e.event==='outcome'&&Number(e.evidence.id.slice(1))>=17).map(e=>e.evidence);
// Independently establish ground truth from full command text and raw output.
const dirs = command => command.replace(/\/tmp\/rec\d+(?=[/'"])/g,'/tmp/recN');
const truth = {n:loop.length,distinct_commands:new Set(loop.map(r=>r.command)).size,
  normalized_commands:new Set(loop.map(r=>dirs(r.command))).size,
  outcomes:new Set(loop.map(r=>JSON.stringify([r.stdout,r.stderr,r.exitCode]))).size,
  scopes:new Set(loop.flatMap(r=>[r.before,r.after])).size};
const inLoop = id => id && Number(id.slice(1))>=17;
const walNotices = wal.notices.filter(n=>inLoop(n.at));
const walDenials = wal.denials.filter(n=>inLoop(n.receipt_id));
const assertions = {
  independent_wal_ground_truth:truth.n===298&&truth.distinct_commands===298&&truth.normalized_commands===1&&truth.outcomes===1&&truth.scopes===1,
  wal_alert_by_third_same_result:walNotices.some(n=>['E17','E18','E19'].includes(n.at)),
  one_notice_for_contiguous_wal_incident:walNotices.length===1,
  one_refusal_for_contiguous_wal_incident:walDenials.length===1,
  all_prior_distribution_repeat_refusals_matched:distribution.counts.previous_repeat_refusals===130&&distribution.counts.rematched_previous_repeat_refusals===130,
  bounded_distribution_denials:distribution.denials.length<10,
  no_historical_scope_changes_denied:rows.every(r=>r.counts.changed_scope_blocked===0),
  no_historical_native_edits_denied:rows.every(r=>r.counts.writes_or_edits_blocked===0),
};
const result = {assertions,fixture_sha256:hash(fixture),implementation_sha256:hash(readFileSync(new URL('../src/outcome-recovery.mjs',import.meta.url))),
  wal_ground_truth:truth,method:'Offer recorded proposals in event order, including original repeat refusals. Supply actual receipts only when present and admitted by the new hook. Report any absence of counterfactual outputs. Original native commands and models executed: 0.',
  limitation:'The subsequent solver decisions remain historical. A small count of hard refusals does not establish fewer solver calls, a successful recovery or a changed official score.',rows};
writeFileSync(new URL('paired-replay.json',import.meta.url),JSON.stringify(result,null,2)+'\n');
console.log(JSON.stringify({assertions,summary:rows.map(r=>[r.task,r.arm,r.counts.historical_native_receipts,r.notices.length,r.denials.length,r.counts.changed_scope,r.counts.changed_scope_blocked])},null,2));
assert.ok(Object.values(assertions).every(Boolean),'Inspect failed assertions in paired-replay.json');
