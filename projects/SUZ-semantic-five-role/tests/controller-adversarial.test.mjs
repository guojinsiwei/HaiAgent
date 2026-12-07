import { test } from 'node:test';
import assert from 'node:assert/strict';
import { deflateSync } from 'node:zlib';
import { SUZController } from '../src/controller.mjs';
import { SemanticTrace } from '../src/semantic-trace.mjs';

process.env.HLD_PLANNER_PROTOCOL = '2';
const instruction = 'Save report.txt and reopen the saved document.';
const clone = structuredClone;

// Actual tiny PNG fixtures with distinct pixels, not edited metadata or image hashes.
function png(red) {
  const crc = bytes => {
    let n = 0xffffffff;
    for (const byte of bytes) {
      n ^= byte;
      for (let bit = 0; bit < 8; bit++) n = (n >>> 1) ^ (0xedb88320 & -(n & 1));
    }
    return (n ^ 0xffffffff) >>> 0;
  };
  const chunk = (kind, value) => {
    const length = Buffer.alloc(4), checksum = Buffer.alloc(4);
    const body = Buffer.concat([Buffer.from(kind), value]);
    length.writeUInt32BE(value.length); checksum.writeUInt32BE(crc(body));
    return Buffer.concat([length, body, checksum]);
  };
  const header = Buffer.alloc(13);
  header.writeUInt32BE(1, 0); header.writeUInt32BE(1, 4); header[8] = 8; header[9] = 6;
  return Buffer.concat([Buffer.from('89504e470d0a1a0a', 'hex'), chunk('IHDR', header),
    chunk('IDAT', deflateSync(Buffer.from([0, red, 0, 0, 255]))), chunk('IEND', Buffer.alloc(0))]).toString('base64');
}
const PNG_A = png(0), PNG_B = png(255);

function create(options = {}) {
  const c = new SUZController({ taskId: 'adversarial', instruction, routeWindow: 1000, ...options });
  c.observe({ base64: PNG_A });
  return c;
}
function act(c, n, { image = PNG_A, command = `pyautogui.click(${n}, 1)`, points = [] } = {}) {
  const dispatched = c.propose({ actions: [command], description: 'Save report.txt', points });
  assert.equal(dispatched.allowed, true);
  c.observe({ base64: image, receipt: { status: 'success', publicMessage: 'GUI action dispatched' } });
  return c.state.recent.at(-1);
}
function conversion(c, { lie = false } = {}) {
  const ctx = c.context('converter'), evidence = ctx.payload.evidence, ids = Object.keys(evidence);
  return { ctx, answer: {
    current_state: { frame_id: ctx.payload.frame_id, app: 'Editor', surface: 'report.txt document',
      visible_facts: [lie ? 'report.txt is saved, reopened and fully correct' : 'Document window is visible'],
      unknowns: lie ? [] : ['Persistence has not been visually verified'] },
    transitions: ids.map(id => ({ evidence_id: id, before_frame_id: evidence[id].frame_ids[0],
      after_frame_id: evidence[id].frame_ids[1], operation: 'Save report.txt',
      observed_changes: [], unchanged: ['Document window'], unknowns: ['Persistence unverified'] })),
    segments: ids.length ? [{ summary: 'Interactions with the document window', evidence_ids: ids }] : []
  } };
}
function convert(c, options) {
  const result = conversion(c, options);
  c.apply('converter', result.answer);
  return result.ctx;
}
function proposal(c, { count = 1, label = 'Save workflow', reviews = null, warning = null } = {}) {
  const ctx = c.context('planner'), ids = c.state.recent.slice(-2);
  const fresh = Array.from({ length: count }, (_, i) => ({ id: `N${i + 1}`,
    hypothesis: `${label} premise ${c.planner.state.nextRouteId + i}`,
    mechanism: `${label} mechanism ${c.planner.state.nextRouteId + i}`, target: 'report.txt document',
    steps: ['Inspect the visible control', 'Use control and verify the document'],
    progress_signal: 'Saved document identity is visible', abandon_when: 'Control remains ineffective', evidence_ids: ids }));
  const answer = { task_model: { problem: instruction, environment: 'Visible editor', unknowns: [] },
    new_routes: fresh,
    evaluations: [...c.planner.state.routes.map(r => ({ route_id: r.id, suitability: .1,
      disposition: 'retain', reason: 'Previous workflow remains historical', evidence_ids: ids })),
    ...fresh.map((r, i) => ({ route_id: r.id, suitability: .9 - i * .1, disposition: 'retain',
      reason: 'Alternative visible workflow', evidence_ids: ids }))],
    reason: 'Follow available GUI evidence', evidence_ids: ids,
    contrast: { dimension: 'mechanism', reason: 'Use another save workflow with visible verification' } };
  if (ctx.payload.diagnosis_required) answer.diagnosis = { alternatives: [{
    hypothesis: 'The current save control is ineffective', check: 'Inspect another save entry point',
    difference: 'Another entry point may expose the missing condition', evidence_ids: ids }] };
  if (ctx.payload.memory.length) answer.memory_review = reviews ?? {
    ids: ctx.payload.memory.map(m => m.id), decision: 'recheck', observed_result: 'Earlier save evidence',
    applicability: 'Reinspect the current document and control', reason: 'Verify remembered conditions before the new workflow' };
  if (warning) answer.visual_warnings = [warning];
  return { ctx, answer };
}
function plan(c, options) { const p = proposal(c, options); c.apply('planner', p.answer); return p; }
function monitor(c, { verdict = 'uncertain', memories = [], warning_updates = [], evidence_ids = c.state.recent.slice(-2) } = {}) {
  c.context('monitor');
  return c.apply('monitor', { verdict, reason: 'Compare current document and preceding action evidence',
    evidence_ids, memories, warning_updates });
}
function contract(c) {
  c.context('critic', 'plan');
  c.apply('critic', { obligations: [{ id: 'G1', quote: 'report.txt', predicate: 'Exact filename saved and reopened' }] }, 'plan');
}
function assessment(c, status = 'met') {
  return { decision: status === 'met' ? 'accept' : 'insufficient', assessments: c.state.obligations.map(o => ({
    id: o.id, status, frame_ids: [c.state.current], basis: status === 'met' ? 'visible_result' : 'insufficient',
    reason: status === 'met' ? 'Scripted current-screen assessment' : 'Saved result is not demonstrated',
    next_step: 'Reopen report.txt through the visible application' })) };
}

test('232 controller actions survive failed conversion batches and an in-flight checkpoint without lost evidence', () => {
  const original = create(); plan(original); convert(original);
  for (let n = 1; n <= 125; n++) {
    act(original, n);
    if (n % 4 === 0) {
      if (n % 20 === 0) {
        const { answer } = conversion(original), before = original.semantic.state;
        answer.transitions.pop();
        assert.throws(() => original.apply('converter', answer), /cover/);
        original.roleError('converter', 'Scripted truncated conversion');
        assert.deepEqual(original.semantic.state, before);
      } else convert(original);
    }
  }
  assert.ok(original.semanticView().pending_count > 0);
  assert.equal(original.semantic.state.records.length, 96);
  assert.equal(original.propose({ actions: ['pyautogui.click(126, 1)'], description: 'Save report.txt' }).allowed, true);
  const snapshot = JSON.parse(JSON.stringify(original.snapshot()));
  const resumed = new SUZController({ taskId: 'adversarial', instruction, routeWindow: 1000, state: snapshot });
  resumed.restoreFrames(original.state.frames.map(f => ({ ...f, base64: PNG_A })));
  assert.throws(() => resumed.propose({ actions: ['pyautogui.click(999, 1)'] }), /pending action/);
  resumed.observe({ base64: PNG_A });
  assert.equal(resumed.state.evidence.E126.semanticRoute, 'D1');
  assert.equal(resumed.state.evidence.E126.frame_ids.join(','), 'F125,F126');
  for (let n = 127; n <= 232; n++) { act(resumed, n); convert(resumed); }
  assert.equal(resumed.state.transitions.length, 232);
  assert.equal(new Set(resumed.state.transitions.map(r => r.id)).size, 232);
  assert.equal(resumed.planner.active().executions, 232);
  assert.equal(resumed.planner.active().complete_observations, 232);
  assert.deepEqual(resumed.planner.state.bindings, {});
  assert.equal(resumed.semanticView().pending_count, 0);
  assert.equal(resumed.semanticView().history_complete, true);
  assert.equal(resumed.semantic.state.lastEvidenceNumber, 232);
  assert.equal(resumed.semantic.state.records.length, 96);
  assert.equal(resumed.semantic.state.records[0].evidence_id, 'E137');
  assert.equal(resumed.semantic.state.segments.length, 32);
  const solver = resumed.context('solver');
  assert.equal(solver.payload.semantic_trace.status, 'fresh');
  assert.equal(solver.payload.semantic_trace.current.frame_id, 'F232');
  assert.equal(solver.images[0].id, 'F232');
  assert.equal(original.state.step, 125);
  assert.equal(original.state.pendingAction.callId, 'A125');
  assert.equal(resumed.propose({ actions: ['DONE'] }).allowed, false);
});

test('every delayed reasoning response is rejected after an actual new observation, then execution continues', () => {
  for (const role of ['converter', 'planner', 'monitor', 'critic']) {
    const c = create(); plan(c); contract(c);
    const stage = role === 'critic' ? 'review' : null;
    c.context(role, stage);
    act(c, 1);
    const before = c.snapshot();
    assert.throws(() => c.apply(role, {}, stage), /stale/, role);
    assert.deepEqual(c.snapshot(), before);
    act(c, 2);
    assert.equal(c.state.evidence.E2.semanticRoute, 'D1');
    assert.equal(c.state.evidence.E2.frame_ids[0], 'F1');
  }
});

test('task identity and foreign frame, transition and memory references cannot contaminate a live controller', () => {
  const c = create(); plan(c); act(c, 1);
  assert.throws(() => new SUZController({ taskId: 'other-task', instruction, state: c.snapshot() }), /cross-task/);
  assert.throws(() => c.visual.forRole({ taskId: 'other-task', role: 'solver', currentFrameId: 'F1', memory: c.memory }), /cross-task/);
  c.context('monitor'); const before = c.snapshot();
  for (const evidence_ids of [['E999'], ['E1', 'F999'], ['E1', 'M999']])
    assert.throws(() => c.apply('monitor', { verdict: 'progress', reason: 'Foreign references', evidence_ids, memories: [] }), /unknown/);
  assert.deepEqual(c.snapshot(), before);
  assert.equal(c.memory.state.items.length, 0);
  act(c, 2); convert(c);
  assert.deepEqual(c.semantic.state.records.map(r => r.evidence_id), ['E1', 'E2']);
  assert.equal(c.propose({ actions: ['DONE'] }).allowed, false);
});

test('plausible but false converter prose cannot grant completion or reach independent Critic evidence', () => {
  const c = create({ semanticCompletionAudit: true }); plan(c); contract(c); act(c, 1);
  convert(c, { lie: true });
  assert.match(c.context('solver').payload.semantic_trace.current.visible_facts[0], /fully correct/);
  assert.equal(c.propose({ actions: ['DONE'] }).allowed, false);
  assert.equal(c.memory.state.items.length, 0);
  for (const stage of ['audit', 'review']) {
    const ctx = c.context('critic', stage);
    assert.equal('semantic_trace' in ctx.payload, false);
    assert.equal(JSON.stringify(ctx.payload).includes('fully correct'), false);
    assert.equal(ctx.images[0].id, 'F1');
  }
  c.context('critic', 'audit');
  c.apply('critic', { decision: 'inspect', target: 'report.txt', requested_effect: 'Saved and reopened file',
    observed_effect: 'Document window only', reason: 'No persistence evidence', frame_ids: ['F1'],
    equivalent: false, unverified: ['Persistence'], next_step: 'Reopen the saved file' }, 'audit');
  c.context('critic', 'review'); c.apply('critic', assessment(c, 'unknown'), 'review');
  assert.equal(c.state.review.accepted, false);
  assert.equal(c.propose({ actions: ['DONE'] }).allowed, false);
  act(c, 2);
  assert.equal(c.state.review, null);
  assert.equal(c.context('solver').payload.semantic_trace.status, 'stale');
});

test('continuous Monitor progress claims do not erase identical-action identical-pixel loop evidence', () => {
  const c = create(); plan(c);
  for (let n = 1; n <= 3; n++) {
    act(c, n, { command: 'pyautogui.click(10, 10)' });
    monitor(c, { verdict: 'progress', evidence_ids: [`E${n}`] });
  }
  assert.equal(c.state.feedback.length, 3);
  assert.equal(c.planner.state.pending.kind, 'repeated_visual_action');
  assert.deepEqual(c.planner.state.pending.evidence_ids, ['E1', 'E2', 'E3']);
  assert.equal(c.state.evidence.E3.task_progress, 'unassessed');
  const { ctx, answer } = proposal(c, { label: 'Menu save' });
  assert.equal(ctx.payload.diagnosis_required, true);
  answer.evaluations.find(r => r.route_id === 'D1').suitability = 1;
  c.apply('planner', answer);
  assert.equal(c.planner.state.active, 'D2');
  assert.equal(c.planner.state.routes.find(r => r.id === 'D1').status, 'stalled');
  act(c, 4, { command: "pyautogui.hotkey('alt', 'f')" });
  assert.equal(c.state.evidence.E4.semanticRoute, 'D2');
  assert.equal(c.planner.state.switches, 1);
});

test('per-memory review survives into the next dispatched route, while rejected plans commit nothing', () => {
  const c = create(); plan(c); act(c, 1); act(c, 2);
  monitor(c, { memories: [
    { kind: 'blocker', conclusion: 'report.txt save button ineffective', condition: 'Same editor control', operation: 'Save report.txt', evidence_ids: ['E1', 'E2'] },
    { kind: 'finding', conclusion: 'report.txt title visible', condition: 'Current document', operation: 'Inspect saved document', evidence_ids: ['E2'] }
  ] });
  const memories = c.context('planner').payload.memory;
  assert.equal(memories.length, 2);
  const reviews = memories.map((m, i) => ({ ids: [m.id], decision: i ? 'not_applicable' : 'recheck',
    observed_result: 'Earlier document screenshot', applicability: 'Inspect the changed save workflow', reason: 'Use current conditions' }));
  const { answer } = proposal(c, { label: 'Menu save', reviews });
  const invalid = clone(answer); invalid.new_routes[0].abandon_when = '';
  const before = c.snapshot();
  assert.throws(() => c.apply('planner', invalid), /semantic route/);
  assert.deepEqual(c.snapshot(), before);
  c.apply('planner', answer);
  assert.equal(c.planner.state.active, 'D2');
  assert.deepEqual(c.planner.active().memory_use.map(r => r.decision), ['recheck', 'not_applicable']);
  assert.equal(c.memory.state.items.length, 2);
  act(c, 3);
  const event = c.state.events.filter(e => e.type === 'action_dispatched').at(-1);
  assert.equal(event.route, 'D2');
  assert.deepEqual(event.memory_use.map(r => r.id), memories.map(r => r.id));
  assert.equal(event.causal_benefit_proven, false);
  assert.equal(c.state.evidence.E3.semanticRoute, 'D2');
});

test('repeated unavailable initial planning keeps ordinary actions alive and later accepts a real route', () => {
  const c = create();
  for (let attempt = 0; attempt < 3; attempt++) {
    c.context('planner'); const before = c.snapshot();
    assert.throws(() => c.apply('planner', {}));
    assert.deepEqual(c.snapshot(), before);
    c.roleError('planner', `Unavailable attempt ${attempt + 1}`);
    assert.equal(c.planner.state.phase, 'degraded');
    assert.equal(c.planner.state.active, null);
    assert.equal(c.planner.state.totalGenerated, 0);
    assert.equal(c.schedule().plan, false);
    let recovery = 0;
    while (!c.schedule().plan && recovery < 20) { act(c, c.state.step + 1); recovery++; }
    assert.ok(recovery > 0 && recovery <= 20);
    assert.equal(c.state.evidence[c.state.recent.at(-1)].semanticRoute, null);
  }
  const p = proposal(c);
  assert.match(p.ctx.payload.previous_error.reason, /attempt 3/);
  c.apply('planner', p.answer);
  assert.equal(c.planner.state.phase, 'solving');
  assert.equal(c.planner.state.protocolFailures, 0);
  assert.equal(c.planner.state.totalGenerated, 1);
  act(c, c.state.step + 1);
  assert.equal(c.state.evidence[c.state.recent.at(-1)].semanticRoute, 'D1');
});

test('planning outage uses an explicitly unverified retained route and cannot fabricate a new route', () => {
  const c = create(); plan(c, { count: 2 }); act(c, 1); act(c, 2);
  monitor(c, { verdict: 'stalled' }); c.context('planner');
  c.roleError('planner', 'Service temporarily unavailable');
  assert.equal(c.planner.state.active, 'D2');
  assert.equal(c.planner.state.totalGenerated, 2);
  assert.equal(c.planner.state.history.at(-1).source, 'fallback_last_evaluation');
  assert.equal(c.planner.state.history.at(-1).semantic_validity, 'unverified_fallback');
  act(c, 3); act(c, 4);
  assert.equal(c.state.evidence.E3.semanticRoute, 'D2');
  monitor(c, { verdict: 'stalled' }); c.context('planner');
  c.roleError('planner', 'Still unavailable and no ready alternative');
  assert.equal(c.planner.state.active, 'D2');
  assert.equal(c.planner.state.totalGenerated, 2);
  assert.ok(c.planner.state.pending);
  act(c, 5);
  assert.equal(c.state.evidence.E5.semanticRoute, 'D2');
  plan(c, { label: 'Recovery save dialog' });
  assert.equal(c.planner.state.active, 'D3');
  assert.equal(c.planner.state.lastError, null);
  act(c, 6);
  assert.equal(c.state.evidence.E6.semanticRoute, 'D3');
});

function warnedController() {
  const c = create(); plan(c);
  for (let n = 1; n <= 2; n++) act(c, n, { points: [{ x: .5, y: .5 }] });
  monitor(c, { verdict: 'stalled' });
  plan(c, { label: 'Alternative menu', warning: { frame_id: 'F2', target: 'report.txt Save button',
    condition: 'Disabled save control in the current editor', diagnosis: 'Two localized clicks had no visible effect',
    cause: 'disabled', confidence: .9, box: [.4, .4, .6, .6], evidence_ids: ['E1', 'E2'] } });
  assert.equal(c.context('solver').payload.visual_warnings[0].style, 'red_cross');
  assert.equal(c.memory.state.items.length, 1);
  return c;
}
function revalidate(c) {
  monitor(c, { warning_updates: [{ id: 'V1', decision: 'revalidate', frame_id: c.state.current,
    reason: 'The localized condition is still visible', box: [.4, .4, .6, .6], condition: 'Same disabled save control' }] });
}

test('Planner warning reaches Solver, becomes stale, revalidates, then clears without banning the actual retry', () => {
  const c = warnedController();
  assert.deepEqual(c.context('critic', 'review').payload.visual_warnings, []);
  act(c, 3, { image: PNG_B });
  assert.equal(c.context('solver').payload.visual_warnings[0].status, 'needs_revalidation');
  revalidate(c);
  assert.equal(c.context('solver').payload.visual_warnings[0].status, 'active');
  assert.equal(c.warnings.state.items[0].expires_step, 5);
  act(c, 4, { image: PNG_B });
  monitor(c, { warning_updates: [{ id: 'V1', decision: 'clear', frame_id: 'F4', reason: 'Current control is enabled' }] });
  assert.deepEqual(c.context('solver').payload.visual_warnings, []);
  assert.equal(c.warnings.state.items[0].status, 'cleared');
  assert.equal(c.memory.state.items.length, 1);
  act(c, 5, { image: PNG_A, command: 'pyautogui.click(50, 50)', points: [{ x: .5, y: .5 }] });
  assert.deepEqual(c.context('solver').payload.visual_warnings, []);
  assert.equal(c.state.evidence.E5.action.points[0].x, .5);
  assert.equal(c.state.evidence.E5.semanticRoute, 'D2');
});

test('revalidation cannot extend a warning deadline or resurrect it into later Solver context', () => {
  const c = warnedController();
  act(c, 3, { image: PNG_B }); revalidate(c);
  act(c, 4, { image: PNG_B }); revalidate(c);
  assert.equal(c.warnings.state.items[0].expires_step, 5);
  act(c, 5, { image: PNG_A });
  assert.equal(c.warnings.state.items[0].status, 'expired');
  revalidate(c);
  assert.equal(c.warnings.state.items[0].status, 'expired');
  assert.deepEqual(c.context('solver').payload.visual_warnings, []);
  assert.ok(c.state.events.some(e => e.type === 'visual_warning_rejected' && /live ID/.test(e.reason)));
  act(c, 6, { points: [{ x: .5, y: .5 }] });
  assert.equal(c.state.evidence.E6.semanticRoute, 'D2');
});

test('malformed Monitor warning collections cannot partially commit feedback or memories', () => {
  const c = create(); plan(c); act(c, 1); c.context('monitor');
  const before = c.snapshot();
  assert.throws(() => c.apply('monitor', { verdict: 'uncertain', reason: 'Current screenshot needs inspection',
    evidence_ids: ['E1'], memories: [{ kind: 'finding', conclusion: 'report.txt title visible',
      condition: 'Current editor', operation: 'Save report.txt', evidence_ids: ['E1'] }],
    warning_updates: { id: 'V1', decision: 'clear', frame_id: 'F1', reason: 'Wrong collection shape' } }), /warning|iterable/);
  assert.deepEqual(c.snapshot(), before);
  monitor(c);
  assert.equal(c.state.lastMonitor, 1);
  assert.equal(c.memory.state.items.length, 0);
  act(c, 2);
  assert.equal(c.state.evidence.E2.semanticRoute, 'D1');
});

function appendTrace(trace, numbers, { summary = 'Neutral interaction', operation = 'Inspect control',
  changes = [], unknowns = ['Outcome unverified'] } = {}) {
  const last = numbers.at(-1), frame = `F${last}`;
  const evidence = Object.fromEntries(numbers.map(n => [`E${n}`, { frame_ids: [`F${n - 1}`, `F${n}`] }]));
  trace.apply({ current_state: { frame_id: frame, app: 'Editor', surface: 'Current document',
    visible_facts: [], unknowns: ['Persistence unverified'] },
  transitions: numbers.map(n => ({ evidence_id: `E${n}`, before_frame_id: `F${n - 1}`, after_frame_id: `F${n}`,
    operation, observed_changes: changes, unchanged: [], unknowns })),
  segments: [{ summary, evidence_ids: numbers.map(n => `E${n}`) }] },
  { currentFrameId: frame, frame_ids: [...new Set([frame, ...Object.values(evidence).flatMap(e => e.frame_ids)])], evidence });
}

test('task-local lexical recall returns an old controller interaction beyond the recent window without admitting memory', () => {
  const c = create(); plan(c);
  for (let n = 1; n <= 13; n++) {
    act(c, n);
    const { answer } = conversion(c);
    answer.segments[0].summary = n === 1 ? 'Pomegranate export dialog' : `Unrelated record ${n}`;
    answer.transitions[0].operation = n === 1 ? 'Select Pomegranate export' : 'Inspect another record';
    answer.transitions[0].unknowns = n === 1 ? ['Pomegranate export persistence remains unverified'] : [];
    if (n === 13) {
      answer.current_state.surface = 'Pomegranate export dialog';
      answer.current_state.visible_facts = ['Pomegranate export control is visible'];
    }
    c.apply('converter', answer);
  }
  assert.equal(c.memory.state.items.length, 0);
  assert.equal(c.semanticView().records.some(r => r.evidence_id === 'E1'), false);
  const recalled = c.semantic.recall('POMEGRANATE export dialog');
  assert.deepEqual(recalled.evidence_ids, ['E1']);
  assert.equal(recalled.segments[0].id, 'S1');
  assert.equal(recalled.records[0].source, 'converter');
  assert.equal(recalled.records[0].attribution, 'visual_interpretation');
  assert.deepEqual(recalled.records[0].unknowns, ['Pomegranate export persistence remains unverified']);
  assert.equal(recalled.records[0].after_frame_id, 'F1');
  assert.equal(c.semanticView().current.frame_id, 'F13');
  assert.deepEqual(c.semantic.recall('coconut billing reconciliation'), { segments: [], records: [], evidence_ids: [] });
  assert.equal(c.propose({ actions: ['DONE'] }).allowed, false);
});

test('recall ranks distinct lexical overlap then recency, returns historical order and obeys two-segment/eight-record bounds', () => {
  const trace = new SemanticTrace({ taskId: 'recall-a' });
  for (let n = 1; n <= 12; n++) appendTrace(trace, [n], {
    summary: n === 1 || n === 3 ? 'Pomegranate orange' : n === 2 ? 'Pomegranate' : n === 12 ? 'Papaya recently opened' : 'Neutral interaction',
    changes: n === 4 ? ['独有蓝莓记录出现'] : [], unknowns: n === 4 ? ['Dragonfruit permission remains unknown'] : ['Outcome unverified'] });
  const before = trace.state;
  assert.deepEqual(trace.recall('pomegranate orange').segments.map(s => s.id), ['S1', 'S3']);
  assert.deepEqual(trace.recall('pomegranate orange', 1).segments.map(s => s.id), ['S3']);
  assert.deepEqual(trace.recall('pomegranate pomegranate pomegranate', 1).segments.map(s => s.id), ['S3']);
  assert.deepEqual(trace.recall('pomegranate', 999).segments.map(s => s.id), ['S2', 'S3']);
  assert.deepEqual(trace.recall('Dragonfruit permission').evidence_ids, ['E4']);
  assert.deepEqual(trace.recall('蓝莓记录').evidence_ids, ['E4']);
  assert.deepEqual(trace.recall('Papaya').evidence_ids, []); // Recent six segments are already in normal context.
  const result = trace.recall('pomegranate');
  result.records[0].operation = 'external modification'; result.segments[0].summary = 'external modification';
  assert.deepEqual(trace.state, before);
  const wide = new SemanticTrace({ taskId: 'recall-wide' });
  for (let first = 1; first <= 32; first += 4)
    appendTrace(wide, [first, first + 1, first + 2, first + 3], { summary: 'Pomegranate group' });
  const bounded = wide.recall('Pomegranate', 99);
  assert.equal(bounded.segments.length, 2);
  assert.equal(bounded.records.length, 8);
  assert.deepEqual(bounded.evidence_ids, ['E1', 'E2', 'E3', 'E4', 'E5', 'E6', 'E7', 'E8']);
});

test('recall is isolated across tasks and stable across checkpoint restoration, with explicit argument bounds', () => {
  const a = new SemanticTrace({ taskId: 'recall-a' }), b = new SemanticTrace({ taskId: 'recall-b' });
  for (let n = 1; n <= 9; n++) {
    appendTrace(a, [n], { summary: n === 1 ? 'Pomegranate' : 'Neutral interaction' });
    appendTrace(b, [n], { summary: n === 1 ? 'Coconut' : 'Neutral interaction' });
  }
  assert.deepEqual(a.recall('Coconut').evidence_ids, []);
  assert.deepEqual(b.recall('Pomegranate').evidence_ids, []);
  const restored = new SemanticTrace({ taskId: 'recall-a', state: JSON.parse(JSON.stringify(a.state)) });
  assert.deepEqual(restored.recall('Pomegranate'), a.recall('Pomegranate'));
  assert.throws(() => new SemanticTrace({ taskId: 'recall-b', state: a.state }), /cross-task/);
  for (const query of ['', '   ', 'the current visible page', '当前 页面 窗口 未知'])
    assert.deepEqual(a.recall(query).evidence_ids, []);
  assert.deepEqual(a.recall('Pomegranate', 0).evidence_ids, []);
  for (const query of [null, {}, 'x'.repeat(8193)]) assert.throws(() => a.recall(query), /recall query/);
  for (const limit of [-1, .5, NaN, Infinity]) assert.throws(() => a.recall('Pomegranate', limit), /recall limit/);
});

test('recall excludes partially evicted evidence and never reconstructs deleted records or segments', () => {
  const trace = new SemanticTrace({ taskId: 'eviction' });
  for (let first = 1; first <= 112; first += 4) appendTrace(trace, [first, first + 1, first + 2, first + 3], {
    summary: first === 1 ? 'Pomegranate lost segment' : first === 17 ? 'Pomegranate retained segment' : 'Neutral interaction' });
  assert.equal(trace.state.records[0].evidence_id, 'E17');
  assert.equal(trace.state.segments[0].id, 'S1');
  assert.deepEqual(trace.recall('Pomegranate').evidence_ids, ['E17', 'E18', 'E19', 'E20']);
  appendTrace(trace, [113]);
  assert.equal(trace.state.records[0].evidence_id, 'E18');
  assert.deepEqual(trace.recall('Pomegranate').evidence_ids, []); // S5 has lost E17; do not return its remaining tail.
  for (let n = 114; n <= 150; n++) appendTrace(trace, [n]);
  assert.equal(trace.state.segments.some(s => s.id === 'S5'), false);
  assert.deepEqual(trace.recall('Pomegranate'), { segments: [], records: [], evidence_ids: [] });
  const restored = new SemanticTrace({ taskId: 'eviction', state: trace.state });
  assert.deepEqual(restored.recall('Pomegranate').evidence_ids, []);
});
