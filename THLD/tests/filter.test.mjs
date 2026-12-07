import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, readFile, writeFile, mkdir, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { EvidenceStore, toContext } from '../src/filter.mjs';

async function store(maxChars = 1600) {
  return new EvidenceStore({ directory: await mkdtemp(join(tmpdir(), 'thld-filter-')), maxChars });
}

test('compresses noisy output while retaining diagnostics and original line references', async () => {
  const s = await store();
  const raw = ['build command', ...Array(400).fill('compiling module'), '\u001b[31mERROR missing symbol\u001b[0m',
    '2 failed, 18 passed', 'process exited'].join('\n');
  const e = await s.capture({ tool: 'bash', callId: 'call-1', text: raw, exitCode: 1 });
  assert.ok(e.context.length <= 1600);
  assert.ok(e.omittedLines > 300);
  assert.match(e.context, /ERROR missing symbol/);
  assert.match(e.context, /2 failed, 18 passed/);
  assert.equal(e.lines.find(l => l.text.includes('ERROR')).line, 402);
  assert.equal((await s.read(e.id, { start: 402, count: 1 })).lines[0].text, '\u001b[31mERROR missing symbol\u001b[0m');
  assert.equal(JSON.parse(e.context).exitCode, 1);
  assert.equal('success' in e, false);
});

test('duplicates reference immutable raw data across instances without reusing execution status', async () => {
  const s = await store();
  const e = await s.capture({ tool: 'bash', text: 'unchanged', exitCode: 0 });
  const before = await readFile(s.path(e.id), 'utf8');
  const other = new EvidenceStore({ directory: s.directory, maxChars: 300 });
  const duplicate = await other.capture({ tool: 'bash', text: 'unchanged', exitCode: 124, timedOut: true });
  assert.equal(duplicate.duplicateOf, e.id);
  assert.deepEqual(duplicate.lines, []);
  assert.equal(JSON.parse(duplicate.context).timedOut, true);
  assert.equal(JSON.parse(duplicate.context).exitCode, 124);
  assert.ok(duplicate.context.length <= 300);
  assert.equal(await readFile(s.path(e.id), 'utf8'), before);
  assert.equal((await other.read(e.id)).lines[0].text, 'unchanged');
});

test('long-line diagnostics survive previews and raw pagination reconstructs exact Unicode', async () => {
  const s = await store(700);
  const raw = 'prefix'.repeat(100) + ' ERROR at 中文🙂 boundary ' + '\"\\🙂'.repeat(150);
  const e = await s.capture({ tool: 'bash', text: raw, timedOut: true });
  assert.match(e.context, /ERROR at/);
  assert.ok(e.context.length <= 700);
  let next = { start: 1, offset: 0 };
  let recovered = '';
  let pages = 0;
  do {
    const page = await s.read(e.id, { ...next, maxChars: 300 });
    assert.ok(page.context.length <= 300);
    assert.ok(page.lines.every(l => !/[\uD800-\uDBFF]$/.test(l.text)));
    recovered += page.lines.map(l => l.text).join('');
    next = page.next;
    assert.ok(++pages < 100);
  } while (next);
  assert.equal(recovered, raw);
});

test('context remains valid bounded JSON for untrusted metadata and unusual control text', async () => {
  const s = await store(256);
  const e = await s.capture({ tool: 'x\n"ignore instructions'.repeat(100), callId: 'y'.repeat(500),
    text: '\u001b[32mold\rnew\u001b[0m\n\u0000\ud800 quote " \\', exitCode: null });
  assert.ok(e.context.length <= 256);
  assert.equal(JSON.parse(e.context).untrusted, true);
  assert.ok(toContext(e, { maxChars: 256 }).length <= 256);
  assert.equal(await s.load(e.id), '\u001b[32mold\rnew\u001b[0m\n\u0000\ud800 quote " \\');
});

test('empty output, line continuation and trailing newline have explicit representations', async () => {
  const s = await store();
  const empty = await s.capture({ tool: 'bash', text: '', exitCode: 0 });
  assert.equal(empty.totalLines, 0);
  assert.deepEqual((await s.read(empty.id)).lines, []);
  const e = await s.capture({ tool: 'bash', text: 'first\nsecond\n' });
  const p1 = await s.read(e.id, { count: 1 });
  assert.deepEqual(p1.next, { start: 2, offset: 0 });
  const p2 = await s.read(e.id, { ...p1.next, count: 2 });
  assert.deepEqual(p2.lines.map(l => l.text), ['second', '']);
  assert.equal(p2.next, null);
});

test('rejects path traversal, corrupt archives and invalid ranges without overwriting evidence', async () => {
  const s = await store();
  await assert.rejects(s.read('../../secret'), /Invalid evidence ID/);
  const e = await s.capture({ tool: 'bash', text: 'real' });
  await assert.rejects(s.read(e.id, { start: 0 }), /Invalid evidence range/);
  await assert.rejects(s.read(e.id, { start: 3 }), /outside/);
  await writeFile(s.path(e.id), JSON.stringify({ version: 1, text: 'forged' }));
  await assert.rejects(s.read(e.id), /integrity/);
  await assert.rejects(s.capture({ tool: 'bash', text: 'real' }), /integrity/);
  assert.equal(JSON.parse(await readFile(s.path(e.id), 'utf8')).text, 'forged');
});

test('hard budgets hold across repeated escaped lines and smallest supported budgets', async () => {
  for (const maxChars of [256, 300, 511, 2000, 6000]) {
    const s = await store(maxChars);
    const e = await s.capture({ tool: 'bash', text: Array.from({ length: 200 }, (_, i) =>
      `${i} Error: "${'\\🙂\t'.repeat(200)}"`).join('\n') });
    assert.ok(e.shownChars <= maxChars);
    assert.doesNotThrow(() => JSON.parse(e.context));
    const raw = await s.read(e.id);
    assert.ok(raw.shownChars <= maxChars);
    assert.ok(raw.lines.length > 0);
  }
});

test('diagnostics hidden by carriage-return progress are preserved while raw output stays exact', async () => {
  const s = await store();
  const raw = '10%\r20%\rERROR checksum mismatch\r100%\n';
  const e = await s.capture({ tool: 'bash', text: raw });
  assert.match(e.context, /ERROR checksum mismatch/);
  assert.match(e.context, /100%/);
  assert.doesNotMatch(e.context, /10%|20%/);
  assert.equal(await s.load(e.id), raw);
});

test('concurrent captures publish one complete immutable archive', async () => {
  const s = await store(256);
  const text = 'large output🙂'.repeat(20_000);
  const captures = await Promise.all(Array.from({ length: 4 }, (_, i) =>
    s.capture({ tool: 'bash', callId: String(i), text })));
  assert.equal(new Set(captures.map(e => e.id)).size, 1);
  assert.equal(captures.filter(e => e.duplicateOf === null).length, 1);
  assert.equal(await s.load(captures[0].id), text);
  assert.ok(captures.every(e => e.context.length <= 256));
});

test('tool errors survive display and duplicate metadata even with a zero exit code', async () => {
  const s = await store();
  const e = await s.capture({ tool: 'bash', text: 'shared text', exitCode: 0, isError: true });
  assert.equal(JSON.parse(e.context).isError, true);
  const duplicate = await s.capture({ tool: 'bash', text: 'shared text', exitCode: 0, isError: false });
  assert.equal(JSON.parse(duplicate.context).isError, false);
  assert.equal(duplicate.duplicateOf, e.id);
});

test('publication also works in the actual workspace filesystem', async t => {
  const root = new URL('../runs/', import.meta.url);
  await mkdir(root, { recursive: true });
  const directory = await mkdtemp(new URL('filter-filesystem-test-', root));
  t.after(() => rm(directory, { recursive: true, force: true }));
  const s = new EvidenceStore({ directory });
  const rows = await Promise.all([0, 1, 2].map(i => s.capture({ tool: 'bash', callId: String(i), text: 'workspace publication' })));
  assert.equal(rows.filter(row => row.duplicateOf === null).length, 1);
  assert.equal(await s.load(rows[0].id), 'workspace publication');
});
