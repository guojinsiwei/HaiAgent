import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Controller } from '../src/core.mjs';
import { defaultPolicy } from '../src/policy.mjs';

// Retain v1 protocol compatibility fixtures; v2 has separate integration coverage.
const legacyPolicy = () => ({...defaultPolicy(),version:1});

const initial = {
  route: 'Parse each record by splitting on commas, then verify record counts.',
  checks: ['Quoted commas preserve the expected record count.']
};
const next = {
  route: 'Parse records with a quote-aware state machine, then verify embedded delimiters.',
  checks: ['Quoted commas preserve the expected record count.']
};
const monitor = { replan: true, reason: 'Quoted delimiters invalidate the current splitting approach.' };

function change(evidence, overrides = {}) {
  return {
    dimension: 'mechanism', before: 'Split every comma into a field',
    after: 'Track quoting state before recognizing a delimiter',
    reason: 'The observed quoted-comma test disproves unconditional delimiter splitting.',
    evidence: [evidence], ...overrides
  };
}

async function setup(t, respond, policy = legacyPolicy()) {
  const directory = await mkdtemp(join(tmpdir(), 'thld-routes-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const calls = [];
  const controller = new Controller({
    task: 'Parse CSV records correctly, including quoted commas.', directory, policy,
    complete: async request => {
      const call = { ...request, prompt: JSON.parse(request.prompt) };
      calls.push(call);
      return JSON.stringify(await respond(call, calls));
    }
  });
  return { controller, calls, directory };
}

async function observeFailure(controller, index) {
  const text = await controller.observe({
    id: `failure-${index}`, tool: 'shell', args: { cmd: `check quoted-case-${index}` },
    text: `quoted-case-${index}: expected 2 records, observed 3`, exitCode: 1
  });
  return JSON.parse(text).id;
}

test('observed failures drive an evidenced route change using the existing three role calls', async t => {
  let evidence;
  const { controller: c, calls, directory } = await setup(t, ({ role }, calls) => {
    if (role === 'monitor') return monitor;
    return calls.length === 1 ? initial : { ...next, change: change(evidence) };
  });
  await c.beforeStep();
  for (let i = 0; i < 3; i++) {
    evidence = await observeFailure(c, i);
    await c.beforeStep();
  }
  assert.deepEqual(calls.map(x => x.role), ['planner', 'monitor', 'planner']);
  assert.equal(c.status.roleCalls, 3);
  assert.equal(c.status.protocolErrors, 0);
  assert.equal(c.route.route, next.route);
  assert.equal(c.failedRoutes.length, 1);
  assert.equal(c.failedRoutes[0].route, initial.route);
  assert.deepEqual(c.failedRoutes[0].evidence, [evidence]);
  assert.match(calls.at(-1).prompt.context, /splitting on commas/);
  assert.ok(calls.at(-1).prompt.context.includes(evidence));
  assert.equal(calls.at(-1).prompt.originalTask, c.task);
  assert.ok(c.panel().includes(next.route));
  assert.ok(!c.panel().includes(initial.route), 'solver panel must not repeat abandoned routes');
  const events = (await readFile(join(directory, 'events.jsonl'), 'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(events.filter(x => x.type === 'route_selected').length, 1);
  const switched = events.filter(x => x.type === 'route_switched');
  assert.equal(switched.length, 1);
  assert.ok(switched[0].from);
  assert.ok(switched[0].to);
  assert.deepEqual(switched[0].change, change(evidence));
});

test('Monitor can retain a productive route without a replacement planning call or failure memory', async t => {
  const { controller: c, calls } = await setup(t, ({ role }) => role === 'monitor'
    ? { replan: false, reason: 'The failure is a missing input fixture; retain the parsing approach.' }
    : initial);
  await c.beforeStep();
  for (let i = 0; i < 3; i++) {
    await observeFailure(c, i);
    await c.beforeStep();
  }
  assert.deepEqual(calls.map(x => x.role), ['planner', 'monitor']);
  assert.equal(c.route.route, initial.route);
  assert.equal(c.failedRoutes.length, 0);
});

const invalidChanges = [
  ['missing change description', evidence => ({ ...next })],
  ['same route with different case and whitespace', evidence => ({
    route: '  PARSE EACH RECORD BY SPLITTING ON COMMAS,   THEN VERIFY RECORD COUNTS. ',
    checks: next.checks, change: change(evidence)
  })],
  ['unchanged mechanism with different case and whitespace', evidence => ({
    ...next, change: change(evidence, { before: 'Split commas', after: '  SPLIT   COMMAS  ' })
  })],
  ['unsupported change dimension', evidence => ({ ...next, change: change(evidence, { dimension: 'command_flags' }) })],
  ['invented observation', evidence => ({ ...next, change: change(evidence, { evidence: ['unseen-evidence'] }) })],
  ['no observation', evidence => ({ ...next, change: change(evidence, { evidence: [] }) })]
];

for (const [name, reply] of invalidChanges) {
  test(`rejects ${name} without losing the current route or retrying the model`, async t => {
    let evidence;
    const { controller: c, calls } = await setup(t, ({ role }, calls) => role === 'monitor'
      ? monitor : calls.length === 1 ? initial : reply(evidence));
    await c.beforeStep();
    evidence = await observeFailure(c, name);
    await c.flow('stalled');
    assert.equal(c.route.route, initial.route);
    assert.equal(c.failedRoutes.length, 0);
    assert.equal(c.status.protocolErrors, 1);
    assert.deepEqual(calls.map(x => x.role), ['planner', 'monitor', 'planner']);
    assert.match(c.feedback, /invalid|reject/i);
    await c.beforeStep();
    assert.equal(calls.length, 3, 'invalid replanning must not create a hidden repair call');
  });
}

test('only Planner receives the last three bounded abandoned-route summaries', async t => {
  const policy = legacyPolicy();
  policy.schedule.maxAuxCalls = 24;
  let evidence;
  let planned = 0;
  const routes = Array.from({ length: 6 }, (_, i) => `Route ${i}: ` + `Approach-${i} `.repeat(50));
  const longReason = 'Quoted delimiters break the current parser. '.repeat(14);
  const { controller: c, calls } = await setup(t, ({ role }) => {
    if (role === 'monitor') return monitor;
    const route = { route: routes[planned], checks: ['Records preserve quoted delimiters.'] };
    if (planned) route.change = change(evidence, {
      before: `Mechanism ${planned - 1}`, after: `Mechanism ${planned}`, reason: longReason
    });
    planned++;
    return route;
  }, policy);
  await c.beforeStep();
  for (let i = 0; i < 5; i++) {
    evidence = await observeFailure(c, i);
    // Direct flows exercise the memory cap independently of the three-recovery guard.
    await c.flow('stalled');
  }
  assert.equal(c.status.protocolErrors, 0);
  assert.equal(calls.length, 11);
  assert.equal(c.failedRoutes.length, 3);
  assert.equal(new Set(c.failedRoutes.map(row => row.id)).size, 3);
  assert.deepEqual(c.failedRoutes.map(row => row.route), routes.slice(2, 5).map(route => route.slice(0, 400)));
  for (const row of c.failedRoutes) {
    assert.ok(row.route.length <= 400);
    assert.ok(row.reason.length <= 240);
    assert.ok(row.evidence.length > 0 && row.evidence.length <= 4);
  }
  const plannerCalls = calls.filter(x => x.role === 'planner');
  assert.deepEqual(plannerCalls.map(x => x.prompt.failedRoutes.length), [0, 0, 1, 2, 3, 3]);
  assert.deepEqual(plannerCalls.at(-1).prompt.failedRoutes.map(row => row.route), routes.slice(1, 4).map(route => route.slice(0, 400)));
  for (const call of calls.filter(x => x.role === 'monitor')) assert.ok(!Object.hasOwn(call.prompt, 'failedRoutes'));
  assert.ok(!c.panel().includes(routes[2].slice(0, 100)));
  assert.ok(!c.panel().includes('failedRoutes'));
});

test('non-stalled planning may retain the route without creating a switch or failed-route memory', async t => {
  const policy = legacyPolicy();
  policy.flow.finish = ['planner', 'critic'];
  const { controller: c, calls, directory } = await setup(t, ({ role }) => role === 'critic'
    ? { complete: false, evidence: [], reason: 'Run the remaining public acceptance check.' }
    : initial, policy);
  await c.beforeStep();
  const routeId = c.routeId;
  await c.flow('finish');
  assert.equal(c.status.protocolErrors, 0);
  assert.equal(c.routeId, routeId);
  assert.deepEqual(c.route, initial);
  assert.equal(c.failedRoutes.length, 0);
  assert.deepEqual(calls.map(x => x.role), ['planner', 'planner', 'critic']);
  const events = (await readFile(join(directory, 'events.jsonl'), 'utf8')).trim().split('\n').map(JSON.parse);
  assert.equal(events.filter(x => x.type === 'route_selected').length, 1);
  assert.equal(events.filter(x => x.type === 'route_switched').length, 0);
});

test('a stale evidence ID in failed-route history cannot substitute for currently shown observations', async t => {
  const policy = legacyPolicy();
  policy.context.recentEvidence = 1;
  let staleEvidence;
  let plans = 0;
  const { controller: c, calls } = await setup(t, ({ role }) => {
    if (role === 'monitor') return monitor;
    plans++;
    if (plans === 1) return initial;
    return {
      ...(plans === 2 ? next : { route: 'Delegate CSV parsing to a standards-compliant parser.', checks: next.checks }),
      change: change(staleEvidence)
    };
  }, policy);
  await c.beforeStep();
  staleEvidence = await observeFailure(c, 'stale');
  await c.flow('stalled');
  assert.equal(c.route.route, next.route);
  const routeId = c.routeId;
  const currentEvidence = await observeFailure(c, 'current');
  await c.flow('stalled');
  const prompt = calls.at(-1).prompt;
  assert.ok(prompt.failedRoutes[0].evidence.includes(staleEvidence));
  assert.ok(!prompt.context.includes(staleEvidence));
  assert.ok(prompt.context.includes(currentEvidence));
  assert.equal(c.route.route, next.route);
  assert.equal(c.routeId, routeId);
  assert.equal(c.failedRoutes.length, 1);
  assert.equal(c.status.protocolErrors, 1);
  assert.equal(calls.length, 5);
});

test('escaped long route history and current evidence share the configured context allowance', async t => {
  const policy = legacyPolicy();
  policy.context.maxChars = 8000;
  policy.schedule.maxAuxCalls = 24;
  let plans = 0;
  let evidence;
  const { controller: c, calls } = await setup(t, ({ role }) => {
    if (role === 'monitor') return { replan: true, reason: '"\\'.repeat(400) };
    const index = plans++;
    const route = {
      route: `Route ${index}: ` + '"\\'.repeat(390),
      checks: Array.from({ length: 8 }, () => '"\\'.repeat(100))
    };
    if (index) route.change = change(evidence, {
      before: 'Before ' + '"\\'.repeat(75),
      after: 'After ' + '"\\'.repeat(75),
      reason: '"\\'.repeat(390)
    });
    return route;
  }, policy);
  await c.beforeStep();
  for (let i = 0; i < 4; i++) {
    evidence = await observeFailure(c, `escaped-${i}`);
    await c.flow('stalled');
  }
  const plannerCalls = calls.filter(x => x.role === 'planner');
  for (const { prompt } of plannerCalls) {
    const historyChars = JSON.stringify({ failedRoutes: prompt.failedRoutes }).length;
    assert.ok(historyChars <= 3000, `history used ${historyChars} characters`);
    assert.ok(prompt.context.length + historyChars <= policy.context.maxChars,
      `context ${prompt.context.length} + history ${historyChars} exceeded ${policy.context.maxChars}`);
  }
  assert.equal(c.status.protocolErrors, 0);
  assert.equal(c.failedRoutes.length, 3, 'transmission clipping must not mutate stored route summaries');
  assert.ok(plannerCalls.at(-1).prompt.failedRoutes.length < c.failedRoutes.length,
    'escaped summaries should be trimmed before they overrun the prompt budget');
});
