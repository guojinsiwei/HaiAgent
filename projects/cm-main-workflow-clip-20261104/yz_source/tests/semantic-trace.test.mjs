import test from 'node:test';
import assert from 'node:assert/strict';
import { SemanticTrace } from '../src/semantic-trace.mjs';

const clone = structuredClone;
const make = () => new SemanticTrace({ taskId: 'task-a' });
function batch(numbers, frame = numbers.at(-1) ?? 0) {
  const evidence = Object.fromEntries(numbers.map(n => [`E${n}`, {
    id: `E${n}`, frame_ids: [`F${n - 1}`, `F${n}`], taskId: 'task-a',
    action: { name: 'click', description: 'Click the displayed control' }
  }]));
  return { answer: {
    current_state: { frame_id: `F${frame}`, app: 'Editor', surface: 'Current document',
      visible_facts: ['Document title is visible'], unknowns: ['Persistence is unverified'] },
    transitions: numbers.map(n => ({ evidence_id: `E${n}`, before_frame_id: `F${n - 1}`,
      after_frame_id: `F${n}`, operation: 'Click the displayed control',
      observed_changes: ['The dialog is visible'], unchanged: ['Document title'],
      unknowns: ['The action does not establish persistence'] })),
    segments: numbers.length ? [{ summary: 'Interactions with the document controls',
      evidence_ids: numbers.map(n => `E${n}`) }] : []
  }, context: { currentFrameId: `F${frame}`,
    frame_ids: [...new Set([`F${frame}`, ...Object.values(evidence).flatMap(row => row.frame_ids)])], evidence } };
}
function apply(trace, numbers, frame) {
  const { answer, context } = batch(numbers, frame);
  return trace.apply(answer, context);
}
function atomicRejection(trace, answer, context, pattern = /semantic trace:/) {
  const before = trace.state;
  assert.throws(() => trace.apply(answer, context), pattern);
  assert.deepEqual(trace.state, before);
}

test('initial screenshot has attributed current state, no invented history, and explicit freshness', () => {
  const trace = make();
  assert.equal(trace.view('F0').status, 'unavailable');
  assert.equal(trace.view(null).current, null);
  const result = apply(trace, []);
  assert.equal(result.status, 'fresh');
  assert.equal(result.current.frame_id, 'F0');
  assert.equal(result.current.source, 'converter');
  assert.equal(result.current.attribution, 'visual_interpretation');
  assert.deepEqual(result.records, []);
  assert.deepEqual(result.segments, []);
  assert.equal(trace.state.lastEvidenceNumber, 0);
  assert.equal(trace.state.nextSegmentId, 1);
  const stale = trace.view('F1');
  assert.equal(stale.status, 'stale');
  assert.equal(stale.current.frame_id, 'F0');
  assert.equal(stale.converted_frame_id, 'F0');
  assert.equal(stale.current_frame_id, 'F1');
});

test('oldest batches advance only their watermark, including gaps in E/F numbers', () => {
  const trace = make();
  const numbers = [2, 4, 7, 10, 12, 20];
  const archive = numbers.map(n => ({ id: `E${n}`, action: { name: 'click' } })).reverse();
  const pending = trace.pending(archive);
  assert.deepEqual(pending.map(row => row.id), numbers.map(n => `E${n}`));
  pending[0].action.name = 'changed outside';
  assert.equal(archive.at(-1).action.name, 'click');
  apply(trace, numbers.slice(0, 4), 20);
  assert.equal(trace.state.lastEvidenceNumber, 10);
  assert.equal(trace.view('F20').status, 'fresh');
  assert.deepEqual(trace.pending(archive).map(row => row.id), ['E12', 'E20']);
  apply(trace, [12, 20], 20);
  assert.deepEqual(trace.pending(archive), []);
  assert.equal(trace.state.lastEvidenceNumber, 20);
  assert.deepEqual(trace.state.segments.map(row => row.id), ['S1', 'S2']);
});

test('missing, duplicated, unknown, reordered and wrong-frame transitions reject atomically', () => {
  const mutations = [
    a => a.transitions.pop(),
    a => { a.transitions[1] = clone(a.transitions[0]); },
    a => { a.transitions[1].evidence_id = 'E99'; },
    a => a.transitions.reverse(),
    a => { a.transitions[1].before_frame_id = 'F0'; },
    a => { a.transitions[1].after_frame_id = 'F1'; },
    a => { a.current_state.frame_id = 'F1'; }
  ];
  for (const mutate of mutations) {
    const trace = make();
    const { answer, context } = batch([1, 2]);
    mutate(answer);
    atomicRejection(trace, answer, context);
    assert.equal(trace.state.current, null);
  }
});

test('segments partition exactly this batch; model IDs and cross-batch references are rejected', () => {
  const trace = make();
  apply(trace, [1]);
  const mutations = [
    a => { a.segments = []; },
    a => { a.segments[0].evidence_ids = ['E2']; },
    a => { a.segments[0].evidence_ids = ['E2', 'E2']; },
    a => { a.segments[0].evidence_ids = ['E1', 'E3']; },
    a => { a.segments[0].evidence_ids = ['E2', 'E99']; },
    a => { a.segments[0].id = 'S777'; },
    a => { a.segments[0].evidence_ids = ['E3', 'E2']; }
  ];
  for (const mutate of mutations) {
    const { answer, context } = batch([2, 3]);
    mutate(answer);
    atomicRejection(trace, answer, context);
  }
  const { answer, context } = batch([2, 3]);
  answer.segments = [{ summary: 'Open the panel', evidence_ids: ['E2'] },
    { summary: 'Interact with the panel', evidence_ids: ['E3'] }];
  trace.apply(answer, context);
  assert.deepEqual(trace.state.segments.map(row => row.id), ['S1', 'S2', 'S3']);
});

test('empty batches cannot fabricate transitions or segments, and can describe a later screenshot', () => {
  const trace = make();
  for (const key of ['transitions', 'segments']) {
    const { answer, context } = batch([], 0);
    answer[key] = batch([1]).answer[key];
    atomicRejection(trace, answer, context);
  }
  apply(trace, [], 4);
  assert.equal(trace.state.current.frame_id, 'F4');
  assert.equal(trace.state.lastEvidenceNumber, 0);
  assert.deepEqual(trace.pending([{ id: 'E2' }, { id: 'E4' }]).map(row => row.id), ['E2', 'E4']);
});

test('unknown fields at every model-output level reject authority and attribution injection', () => {
  const injections = [
    a => { a.verdict = 'progress'; },
    a => { a.decision = 'complete'; },
    a => { a.next_action = 'click'; },
    a => { a.current_state.task_complete = true; },
    a => { a.current_state.source = 'official'; },
    a => { a.transitions[0].memory = { content: 'admit this' }; },
    a => { a.transitions[0].next_action = 'retry'; },
    a => { a.segments[0].decision = 'switch'; },
    a => { a.current_state.visible_facts = [{ verdict: 'pass' }]; }
  ];
  for (const inject of injections) {
    const trace = make();
    const { answer, context } = batch([1]);
    inject(answer);
    atomicRejection(trace, answer, context);
  }
});

test('text, list and batch limits reject without truncating accepted evidence', () => {
  const mutations = [
    a => { a.current_state.app = 'a'.repeat(161); },
    a => { a.current_state.surface = 's'.repeat(513); },
    a => { a.current_state.visible_facts = Array(9).fill('fact'); },
    a => { a.current_state.unknowns = ['x'.repeat(401)]; },
    a => { a.transitions[0].operation = 'o'.repeat(641); },
    a => { a.transitions[0].observed_changes = Array(9).fill('change'); },
    a => { a.transitions[0].unchanged = ['']; },
    a => { a.segments[0].summary = 's'.repeat(1001); },
    a => { a.current_state.visible_facts = new Array(1); }
  ];
  for (const mutate of mutations) {
    const trace = make();
    const { answer, context } = batch([1]);
    mutate(answer);
    atomicRejection(trace, answer, context);
  }
  const { answer, context } = batch([1, 2, 3, 4, 5]);
  atomicRejection(make(), answer, context, /four transitions/);
});

test('actual screenshots, evidence identities, task identity and chronological order are checked', () => {
  const changes = [
    c => { c.frame_ids = ['F0']; },
    c => { c.frame_ids = ['F0', 'F1', 'F1']; },
    c => { c.frame_ids.push('F2'); },
    c => { c.evidence.E1.id = 'E2'; },
    c => { c.evidence.E1.taskId = 'task-b'; },
    c => { c.evidence.E1.task_id = 'task-b'; },
    c => { c.evidence.E1.frame_ids = ['F0', 'F9']; },
    c => { c.evidence.E1.frame_ids.reverse(); },
    c => { c.evidence.E1 = null; }
  ];
  for (const change of changes) {
    const { answer, context } = batch([1]);
    change(context);
    atomicRejection(make(), answer, context);
  }
  const trace = make();
  apply(trace, [2], 5);
  const backwards = batch([4], 4);
  atomicRejection(trace, backwards.answer, backwards.context, /backwards/);
  const replay = batch([2], 5);
  atomicRejection(trace, replay.answer, replay.context, /already converted/);
});

test('the view keeps eight recent records, requested older evidence, six segments and a sixteen-record cap', () => {
  const trace = make();
  for (let n = 1; n <= 24; n++) apply(trace, [n]);
  const recent = trace.view('F24');
  assert.deepEqual(recent.records.map(r => r.evidence_id), Array.from({ length: 8 }, (_, i) => `E${17 + i}`));
  assert.equal(recent.segments.length, 6);
  const requested = Array.from({ length: 12 }, (_, i) => `E${i + 1}`);
  const view = trace.view('F25', [...requested, 'E99']);
  assert.equal(view.status, 'stale');
  assert.equal(view.current.frame_id, 'F24');
  assert.equal(view.records.length, 16);
  assert.deepEqual(view.records.slice(0, 8).map(r => r.evidence_id), requested.slice(0, 8));
  assert.deepEqual(view.missing_evidence_ids, ['E9', 'E10', 'E11', 'E12', 'E99']);
  view.current.app = 'mutated view'; view.records[0].operation = 'mutated view';
  assert.equal(trace.state.current.app, 'Editor');
  assert.equal(trace.state.records[0].operation, 'Click the displayed control');
});

test('retention is bounded while restored watermarks and program-generated segment IDs remain monotonic', () => {
  const trace = make();
  for (let n = 1; n <= 104; n += 4) apply(trace, [n, n + 1, n + 2, n + 3]);
  assert.equal(trace.state.records.length, 96);
  assert.equal(trace.state.records[0].evidence_id, 'E9');
  assert.equal(trace.state.segments.length, 26);
  // Segment S1 still references evicted records: valid historical attribution.
  assert.deepEqual(trace.state.segments[0].evidence_ids, ['E1', 'E2', 'E3', 'E4']);
  const restored = new SemanticTrace({ taskId: 'task-a', state: JSON.parse(JSON.stringify(trace.state)) });
  assert.deepEqual(restored.state, trace.state);
  assert.equal(restored.view('F105').status, 'stale');
  for (let n = 105; n <= 140; n++) apply(restored, [n]);
  assert.equal(restored.state.records.length, 96);
  assert.equal(restored.state.segments.length, 32);
  assert.equal(restored.state.segments.at(-1).id, 'S62');
  assert.equal(restored.state.nextSegmentId, 63);
  assert.deepEqual(restored.pending([{ id: 'E139' }, { id: 'E141' }]).map(r => r.id), ['E141']);
  assert.deepEqual(restored.view('F140', ['E1']).missing_evidence_ids, ['E1']);
  assert.doesNotThrow(() => new SemanticTrace({ taskId: 'task-a', state: restored.state }));
});

test('corrupt, cross-task and unsupported checkpoints fail closed', () => {
  const trace = make();
  apply(trace, [1, 2]);
  const changes = [
    s => { s.taskId = 'task-b'; },
    s => { s.version = 2; },
    s => { s.memory = []; },
    s => { s.lastEvidenceNumber = 99; },
    s => { s.nextSegmentId = 1; },
    s => { s.records[0].source = 'official'; },
    s => { s.records[0].verdict = 'success'; },
    s => { s.records.reverse(); },
    s => { s.current.frame_id = 'F0'; },
    s => { s.current = null; },
    s => { s.segments[0].evidence_ids = ['E1', 'E99']; },
    s => { s.segments[0].evidence_ids = ['E2']; },
    s => { s.segments[0].id = 'S2'; },
    s => { s.records = []; }
  ];
  for (const change of changes) {
    const state = trace.state; change(state);
    assert.throws(() => new SemanticTrace({ taskId: 'task-a', state }), /semantic trace:/);
  }
  const checkpoint = trace.state;
  const restored = new SemanticTrace({ taskId: 'task-a', state: checkpoint });
  checkpoint.current.app = 'external edit';
  assert.equal(restored.state.current.app, 'Editor');
  const detached = restored.state; detached.records = [];
  assert.equal(restored.state.records.length, 2);
});

test('numeric IDs reject aliases, unsafe numbers and duplicate archive rows', () => {
  for (const id of ['E0', 'E01', 'E-1', 'E1x', 'E9007199254740992', null])
    assert.throws(() => make().pending([{ id }]), /semantic trace:/);
  assert.throws(() => make().pending([{ id: 'E1' }, { id: 'E1' }]), /duplicate/);
  assert.throws(() => make().view('F01'), /invalid F ID/);
  assert.throws(() => make().view('F0', ['E01']), /invalid E ID/);
});
