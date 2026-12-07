import { createHash, randomUUID } from 'node:crypto';
import { mkdir, writeFile, readFile, lstat, rename, unlink, rmdir } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { stripVTControlCharacters } from 'node:util';
import { setTimeout as delay } from 'node:timers/promises';

const ID = /^[a-f0-9]{16}$/;
const IMPORTANT = /\b(error|fatal|exception|traceback|failed|failure|panic|assertion|timeout|timed out|denied|not found|cannot|can't)\b/i;
const SUMMARY = /\b(\d+\s+(passed|failed|errors?|skipped)|tests?\s+(passed|failed)|test summary|exit code|return code)\b/i;
// Only labelled timing fields normalize. Accuracy, counts and versions stay distinct.
const TIMING = /\b(elapsed(?:\s+time)?|runtime|wall(?:\s+time)?|time|timing|duration)\s*[:=]\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?\s*(ns|us|μs|ms|s|sec(?:onds?)?|minutes?|mins?)\b/gi;
const hash = text => createHash('sha256').update(JSON.stringify(text)).digest('hex');

function budget(value) {
  if (!Number.isInteger(value) || value < 128 || value > 1_000_000) throw new RangeError('maxChars must be in 128..1000000');
  return value;
}

function prefix(text, size) {
  let end = Math.max(0, Math.min(size, text.length));
  if (end && end < text.length && /[\uD800-\uDBFF]/.test(text[end - 1])) end--;
  return text.slice(0, end);
}

function excerpt(text, size) {
  if (text.length <= size) return text;
  if (size < 32) return prefix(text, Math.max(0, size - 1)) + '…';
  const marker = ' … ', room = size - marker.length, start = Math.floor(room * 0.65);
  const diagnostic = IMPORTANT.exec(text) ?? SUMMARY.exec(text);
  if (diagnostic && diagnostic.index > start && diagnostic.index < text.length - (room - start)) {
    let from = Math.max(0, diagnostic.index - Math.floor(room / 5));
    if (/[\uDC00-\uDFFF]/.test(text[from])) from++;
    return marker + prefix(text.slice(from), room);
  }
  let tail = text.length - (room - start);
  if (/[\uDC00-\uDFFF]/.test(text[tail])) tail++;
  return prefix(text, start) + marker + text.slice(tail);
}

export function contentFingerprint(text) {
  return hash(stripVTControlCharacters(text).replace(TIMING, (_match, label, unit) => `${label.toLowerCase()}=# ${unit.toLowerCase()}`));
}

function displayLines(text) {
  const raw = text === '' ? [] : text.split('\n'), candidates = [];
  let previous;
  for (let index = 0; index < raw.length; index++) {
    const parts = stripVTControlCharacters(raw[index]).replace(/\r$/, '').split('\r');
    // Preserve diagnostics obscured by progress-line rewrites.
    const clean = [...new Set([...parts.slice(0, -1).filter(p => IMPORTANT.test(p) || SUMMARY.test(p)), parts.at(-1)])]
      .join(' | ').replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '');
    if (clean === previous) continue;
    previous = clean;
    if (!clean.trim() && index > 1 && index < raw.length - 2) continue;
    const priority = (IMPORTANT.test(clean) ? 100 : 0) + (SUMMARY.test(clean) ? 80 : 0)
      + (index < 2 ? 30 : 0) + (index >= raw.length - 3 ? 50 : 0);
    candidates.push({ line: index + 1, text: clean, priority });
  }
  return { totalLines: raw.length, candidates };
}

function preview(evidence, maxChars) {
  budget(maxChars);
  const status = `exit=${evidence.exitCode ?? '?'}${evidence.timedOut ? ' timeout' : ''}${evidence.isError ? ' error' : ''}`;
  const header = `@${evidence.id} ${status}`;
  const candidates = evidence.candidates ?? evidence.lines ?? [];
  if (evidence.duplicateOf) {
    const context = header + ' same';
    return { context, lines: [], omittedLines: evidence.totalLines, truncated: true };
  }
  if (evidence.timingOnly) {
    const base = header + ` timing-only; prior @${evidence.timingOf}`;
    // Expose current measurements even when the repeated surrounding log is
    // suppressed. A speed improvement must still be judged against task checks.
    const measurements = candidates.flatMap(c => c.text.match(TIMING) ?? []).slice(0, 3).join('; ');
    const context = base + (measurements ? '\n' + excerpt(measurements, maxChars - base.length - 1) : '');
    return { context, lines: [], omittedLines: evidence.totalLines, truncated: true };
  }
  const full = candidates.map(c => c.text).join('\n');
  if (header.length + (full ? 1 + full.length : 0) <= maxChars && candidates.length === evidence.totalLines) {
    return { context: header + (full ? '\n' + full : ''), lines: candidates, omittedLines: 0, truncated: false };
  }
  const marker = '\n[excerpt; retrieve @' + evidence.id + ']';
  let room = maxChars - header.length - marker.length;
  const chosen = [], ranked = [...candidates].sort((a, b) => b.priority - a.priority || a.line - b.line);
  for (const line of ranked) {
    if (room < 12 || chosen.length >= 48) break;
    const label = `${line.line}: `;
    const text = excerpt(line.text, Math.min(500, room - label.length - 1));
    if (text.length === 0 && line.text.length) continue;
    chosen.push({ ...line, text, excerpt: text !== line.text });
    room -= label.length + text.length + 1;
  }
  chosen.sort((a, b) => a.line - b.line);
  const context = header + chosen.map(c => `\n${c.line}: ${c.text}`).join('') + marker;
  if (context.length > maxChars) throw new Error('Evidence preview exceeded budget');
  return { context, lines: chosen, omittedLines: Math.max(0, evidence.totalLines - chosen.length), truncated: true };
}

export function toContext(evidence, { maxChars = evidence.maxChars ?? 3000 } = {}) {
  return preview(evidence, maxChars).context;
}
export const render = toContext;

/** Immutable raw archive and compact, source-addressable terminal deltas. */
export class EvidenceStore {
  constructor({ directory, maxChars = 3000 } = {}) {
    if (typeof directory !== 'string' || !directory) throw new TypeError('directory is required');
    this.directory = resolve(directory);
    this.maxChars = budget(maxChars);
    this.seen = new Map();
  }

  path(id) {
    if (typeof id !== 'string' || !ID.test(id)) throw new TypeError('Invalid evidence ID');
    return join(this.directory, `${id}.json`);
  }

  async load(id) {
    const path = this.path(id), stat = await lstat(path);
    if (!stat.isFile() || stat.isSymbolicLink()) throw new Error('Evidence must be a regular file');
    const record = JSON.parse(await readFile(path, 'utf8'));
    if (record.version !== 2 || typeof record.text !== 'string' || hash(record.text) !== record.sha256 || !record.sha256.startsWith(id)) {
      throw new Error('Evidence integrity check failed');
    }
    return record.text;
  }

  async capture({ tool, callId = '', text, exitCode = null, timedOut = false, isError = false }) {
    if (typeof text !== 'string' || typeof tool !== 'string' || typeof callId !== 'string') throw new TypeError('tool, callId and text must be strings');
    if (exitCode !== null && !Number.isSafeInteger(exitCode)) throw new TypeError('Invalid exitCode');
    if (typeof timedOut !== 'boolean' || typeof isError !== 'boolean') throw new TypeError('Invalid execution status');
    await mkdir(this.directory, { recursive: true });
    const sha256 = hash(text), id = sha256.slice(0, 16);
    let duplicateOf = null;
    const target = this.path(id), lock = join(this.directory, `.publish-${id}.lock`);
    const temporary = join(this.directory, `.pending-${randomUUID()}.json`);
    let owned = false, pending = false;
    try {
      for (let attempt = 0; attempt < 250; attempt++) {
        try { await mkdir(lock); owned = true; break; }
        catch (error) {
          if (error.code !== 'EEXIST') throw error;
          try {
            if (await this.load(id) !== text) throw new Error('Evidence ID collision');
            duplicateOf = id; break;
          } catch (readError) { if (readError.code !== 'ENOENT') throw readError; }
          await delay(20);
        }
      }
      if (!owned && !duplicateOf) throw new Error(`Evidence publication pending: ${id}`);
      if (owned) {
        try {
          if (await this.load(id) !== text) throw new Error('Evidence ID collision');
          duplicateOf = id;
        } catch (error) {
          if (error.code !== 'ENOENT') throw error;
          pending = true;
          await writeFile(temporary, JSON.stringify({ version: 2, sha256, text }), { flag: 'wx', mode: 0o600 });
          await rename(temporary, target); pending = false;
        }
      }
    } finally {
      try { if (pending) await unlink(temporary).catch(error => { if (error.code !== 'ENOENT') throw error; }); }
      finally { if (owned) await rmdir(lock); }
    }
    const fingerprint = contentFingerprint(text), key = JSON.stringify([tool, exitCode, timedOut, isError, fingerprint]);
    const prior = this.seen.get(key);
    // An existing archive alone cannot suppress a first observation in this run,
    // or a repeated body whose execution status/tool has changed.
    duplicateOf = prior === id ? id : null;
    const timingOnly = !!prior && prior !== id;
    this.seen.set(key, id);
    if (this.seen.size > 256) this.seen.delete(this.seen.keys().next().value);
    const { totalLines, candidates } = displayLines(text);
    const evidence = { id, sha256, tool, callId, exitCode, timedOut, isError, rawChars: text.length, totalLines,
      duplicateOf, timingOnly, timingOf: timingOnly ? prior : null, contentFingerprint: fingerprint,
      changed: !duplicateOf && !timingOnly, candidates, maxChars: this.maxChars };
    const view = preview(evidence, this.maxChars);
    return { ...evidence, ...view, shownChars: view.context.length };
  }

  toContext(evidence, options = {}) { return toContext(evidence, { maxChars: this.maxChars, ...options }); }

  /** Read exact original lines with continuation offsets, without ANSI stripping. */
  async read(id, { start = 1, count = 80, offset = 0, maxChars = this.maxChars } = {}) {
    budget(maxChars);
    if (!Number.isSafeInteger(start) || start < 1 || !Number.isInteger(count) || count < 1 || count > 200
      || !Number.isSafeInteger(offset) || offset < 0) throw new RangeError('Invalid evidence range');
    const raw = await this.load(id), source = raw === '' ? [] : raw.split('\n');
    if (start > source.length + 1 || (start <= source.length && offset > source[start - 1].length)
      || (start > source.length && offset !== 0)) throw new RangeError('Evidence range is outside the output');
    const out = { untrusted: true, id, totalLines: source.length, lines: [], next: null };
    let context = `@${id} raw`;
    for (let index = start - 1; index < Math.min(source.length, start - 1 + count); index++) {
      const from = index === start - 1 ? offset : 0, label = `\n${index + 1}:${from} `;
      const text = source[index].slice(from), fragment = prefix(text, maxChars - context.length - label.length - 50);
      if (!fragment && text) { out.next = { start: index + 1, offset: from }; break; }
      const complete = fragment.length === text.length;
      out.lines.push({ line: index + 1, offset: from, text: fragment, complete });
      context += label + fragment;
      out.next = complete ? (index + 1 < source.length ? { start: index + 2, offset: 0 } : null)
        : { start: index + 1, offset: from + fragment.length };
      if (!complete) break;
    }
    if (out.next) context += `\n[next ${out.next.start}:${out.next.offset}]`;
    if (context.length > maxChars) throw new Error('Evidence range exceeded budget');
    return { ...out, context, shownChars: context.length, truncated: out.next !== null };
  }
}
