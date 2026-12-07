import {readFileSync} from 'node:fs';
import {gunzipSync} from 'node:zlib';
import test from 'node:test';
import assert from 'node:assert/strict';
import {observeOutcome, beforeOutcome} from '../src/outcome-recovery.mjs';

// This projection retains exact Bash arguments, both full-stream hashes,
// workspace fingerprints, and the flags used by the observer. The stdout and
// stderr fields contain only their original nonempty/empty status.
const fixture = JSON.parse(gunzipSync(readFileSync(new URL('observed-cycle-receipts.json.gz', import.meta.url))));
const corpus = fixture['gcode-to-text'];
const select = (start,end) => corpus.filter(row => {
  const id = Number(row.id?.slice(1));
  return id >= start && id <= end;
});
const first = select(125,127);
const second = select(138,140);

test('831 recorded outcomes yield one new notice, with the two exact matching sequences', () => {
  const notifications = [];
  let total = 0;
  for (const [task, rows] of Object.entries(fixture)) {
    const state = {};
    for (const row of rows) {
      total++;
      const notice = observeOutcome(state, row);
      if (notice?.kind === 'recurring_sequence') notifications.push([task, notice.evidence_ids]);
    }
  }
  assert.equal(total,831);
  assert.deepEqual(notifications, [['gcode-to-text',['E125','E126','E127','E138','E139','E140']]]);
});

test('a recurring sequence survives checkpointing, emits once, and admits another execution', () => {
  let state = {};
  for (const row of first) observeOutcome(state,row);
  state = JSON.parse(JSON.stringify(state));
  for (const row of second) observeOutcome(state,row);
  assert.equal(state.pendingNotice.kind,'recurring_sequence');
  assert.equal(beforeOutcome(state,{name:'bash',arguments:second[0].arguments},second[0].before),null);
  delete state.pendingNotice;
  for (const row of [...second,...second]) assert.equal(observeOutcome(state,row),null);
});

test('a different output, intervening write, unknown stream, or changed workspace prevents a sequence match', () => {
  const alternateOutput = {...second[1],rawHashes:{...second[1].rawHashes,stdout:'different'}};
  const unknownStream = {...second[1],rawHashes:undefined};
  const workspaceChanged = second.map(row => ({...row,before:'sha256:fresh',after:'sha256:fresh'}));
  for (const continuation of [[second[0],alternateOutput,second[2]], [second[0],unknownStream,second[2]],
    [{...second[0],tool:'write'},...second],workspaceChanged]) {
    const state = {};
    for (const row of [...first,...continuation]) assert.equal(observeOutcome(state,row),null);
  }
});
