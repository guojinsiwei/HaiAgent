import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { EvidenceStore, contentFingerprint } from '../src/filter.mjs';

async function store(t, maxChars = 1000) {
  const directory = await mkdtemp(join(tmpdir(), 't-hld-filter-'));
  t.after(() => rm(directory, { recursive: true, force: true }));
  return new EvidenceStore({ directory, maxChars });
}
const observe = (s, text, options = {}) => s.capture({ tool: 'bash', text, exitCode: 0, ...options });

test('short and empty outputs pay only a compact identity/status header', async t => {
  const s = await store(t);
  for (const text of ['', 'ok', '3 passed', 'answer=0.00000000001']) {
    const e = await observe(s, text);
    assert.ok(e.shownChars <= text.length + 32);
    assert.match(e.id, /^[a-f0-9]{16}$/);
    assert.match(e.context, /exit=0/);
    assert.ok(e.context.includes(text));
    assert.equal(e.truncated, false);
  }
});

test('large output preserves diagnostic lines, source addresses, and hard preview bound', async t => {
  const s = await store(t, 500);
  const raw = Array.from({ length: 1000 }, (_, i) => `download chunk ${i}: completed`).join('\n')
    + '\nFATAL: missing library libsolver.so\n2 tests passed, 1 failed';
  const e = await observe(s, raw, { exitCode: 1 });
  assert.ok(e.shownChars <= 500);
  assert.ok(e.shownChars < raw.length / 10);
  assert.match(e.context, /FATAL: missing library/);
  assert.match(e.context, /2 tests passed, 1 failed/);
  assert.match(e.context, /excerpt; retrieve @/);
  assert.equal(await s.load(e.id), raw);
});

test('exact repeated output is a compact reference and status changes remain new evidence', async t => {
  const s = await store(t), raw = 'probe result = 12\n' + 'row details\n'.repeat(30);
  const first = await observe(s, raw);
  const second = await observe(s, raw);
  assert.equal(second.id, first.id);
  assert.equal(second.duplicateOf, first.id);
  assert.equal(second.changed, false);
  assert.ok(second.shownChars < 40);
  const changed = await observe(s, raw, { exitCode: 1, isError: true });
  assert.equal(changed.changed, true);
  assert.equal(changed.duplicateOf, null);
  assert.match(changed.context, /exit=1 error/);
});

test('only labelled timing changes collapse; accuracy and counts remain distinct', async t => {
  const s = await store(t);
  const one = await observe(s, 'elapsed: 12.34 ms\naccuracy=0.91\n4 passed');
  const two = await observe(s, 'elapsed: 12.35 ms\naccuracy=0.91\n4 passed');
  assert.equal(two.timingOnly, true);
  assert.equal(two.timingOf, one.id);
  assert.equal(two.changed, false);
  assert.match(two.context, /timing-only/);
  assert.equal(await s.load(two.id), 'elapsed: 12.35 ms\naccuracy=0.91\n4 passed');
  assert.equal((await observe(s, 'elapsed: 12.35 ms\naccuracy=0.92\n4 passed')).changed, true);
  assert.equal((await observe(s, 'elapsed: 12.35 ms\naccuracy=0.92\n5 passed')).changed, true);
  assert.notEqual(contentFingerprint('0.001 5000'), contentFingerprint('0.002 5000'));
});

test('Unicode raw retrieval paginates without splitting surrogate pairs or changing bytes', async t => {
  const s = await store(t, 128), raw = '🧠中'.repeat(500) + '\nsecond line\n';
  const e = await observe(s, raw);
  let next = { start: 1, offset: 0 }, collected = new Map(), guard = 0;
  do {
    const page = await s.read(e.id, { ...next, count: 200, maxChars: 128 });
    assert.ok(page.context.length <= 128);
    for (const line of page.lines) {
      assert.ok(!/[\uD800-\uDBFF]$/.test(line.text));
      collected.set(line.line, (collected.get(line.line) ?? '') + line.text);
    }
    assert.notDeepEqual(page.next, next);
    next = page.next;
    assert.ok(++guard < 100);
  } while (next);
  assert.equal([...collected.values()].join('\n'), raw);
});

test('carriage-return progress rewrites cannot obscure errors', async t => {
  const s = await store(t), raw = '\u001b[31mERROR: failed download\u001b[0m\rprogress=100%';
  const e = await observe(s, raw);
  assert.match(e.context, /ERROR: failed download/);
  assert.equal(await s.load(e.id), raw);
});

test('timeout and error statuses survive the minimum preview budget', async t => {
  const s = await store(t, 128);
  const e = await observe(s, 'X'.repeat(10000), { exitCode: 124, timedOut: true, isError: true });
  assert.ok(e.shownChars <= 128);
  assert.match(e.context, /exit=124 timeout error/);
  assert.ok(s.toContext(e, { maxChars: 128 }).length <= 128);
});

test('diagnostics in the middle of an oversized line survive excerpting', async t => {
  const s = await store(t, 500);
  const e = await observe(s, 'x'.repeat(2000) + ' ERROR missing libsolver.so ' + 'y'.repeat(2000), { exitCode: 1 });
  assert.match(e.context, /ERROR missing libsolver.so/);
  assert.ok(e.shownChars <= 500);
});

test('path traversal and archive tampering are rejected', async t => {
  const s = await store(t), e = await observe(s, 'trusted archive bytes');
  await assert.rejects(s.load('../escape'), /Invalid evidence ID/);
  const record = JSON.parse(await readFile(s.path(e.id), 'utf8'));
  record.text = 'changed';
  await writeFile(s.path(e.id), JSON.stringify(record));
  await assert.rejects(s.load(e.id), /integrity/);
  await assert.rejects(observe(s, 'trusted archive bytes'), /integrity/);
});

test('concurrent captures retain a single immutable complete archive', async t => {
  const s = await store(t), raw = 'repeat me exactly\n'.repeat(400);
  const rows = await Promise.all(Array.from({ length: 8 }, () => observe(s, raw)));
  assert.equal(new Set(rows.map(x => x.id)).size, 1);
  assert.equal(await s.load(rows[0].id), raw);
});

test('historical-shaped long probe replay is bounded without claiming token savings', async t => {
  const s = await store(t), raw = 'elapsed: 12.34 ms\n' + 'diagnostic row\n'.repeat(50);
  const rows = [];
  for (let i = 0; i < 127; i++) rows.push(await observe(s, raw.replace('12.34', String(12 + i / 100))));
  const chars = rows.reduce((n, x) => n + x.rawChars, 0);
  const shown = rows.reduce((n, x) => n + x.shownChars, 0);
  assert.ok(shown < chars * 0.15, `display ratio ${shown / chars}`);
  assert.equal(rows.filter(x => x.timingOnly).length, 126);
  assert.equal(await s.load(rows.at(-1).id), raw.replace('12.34', '13.26'));
});
