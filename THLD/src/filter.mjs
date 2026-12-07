import { createHash, randomUUID } from 'node:crypto';
import { mkdir, writeFile, readFile, lstat, rename, unlink, rmdir } from 'node:fs/promises';
import { resolve, join } from 'node:path';
import { stripVTControlCharacters } from 'node:util';
import { setTimeout as delay } from 'node:timers/promises';

const ID = /^[a-f0-9]{64}$/;
const IMPORTANT = /\b(error|fatal|exception|traceback|failed|failure|panic|assertion|timeout|timed out|denied|not found|cannot|can't)\b/i;
const SUMMARY = /\b(\d+\s+(passed|failed|errors?|skipped)|tests?\s+(passed|failed)|test summary|exit code|return code)\b/i;

function budget(value) {
  if (!Number.isInteger(value) || value < 256 || value > 1_000_000) {
    throw new RangeError('maxChars must be an integer between 256 and 1000000');
  }
  return value;
}

function prefix(text, size) {
  let end = Math.max(0, Math.min(size, text.length));
  if (end && end < text.length && /[\uD800-\uDBFF]/.test(text[end - 1])) end--;
  return text.slice(0, end);
}

function excerpt(text, size) {
  if (text.length <= size) return text;
  if (size < 45) return prefix(text, Math.max(0, size - 1)) + '…';
  const mark = ' … [excerpt] … ';
  const match = IMPORTANT.exec(text) ?? SUMMARY.exec(text);
  const available = size - mark.length;
  if (match && match.index > available / 2) {
    const begin = Math.max(0, match.index - Math.floor(available / 4));
    return mark + prefix(text.slice(begin), available);
  }
  const head = Math.floor(available * 0.65);
  let tailStart = text.length - (available - head);
  if (/[\uDC00-\uDFFF]/.test(text[tailStart])) tailStart++;
  return prefix(text, head) + mark + text.slice(tailStart);
}

function hash(text) {
  // JSON preserves every JavaScript string code unit, including lone surrogates.
  return createHash('sha256').update(JSON.stringify(text)).digest('hex');
}

function displayLines(text) {
  const raw = text === '' ? [] : text.split('\n');
  const selected = [];
  let previous = null;
  for (let index = 0; index < raw.length; index++) {
    // Collapse progress rewrites but retain diagnostic segments that they obscure.
    const segments = stripVTControlCharacters(raw[index]).replace(/\r$/, '').split('\r');
    const clean = [...new Set([...segments.slice(0, -1).filter(part => IMPORTANT.test(part) || SUMMARY.test(part)),
      segments.at(-1)])].join(' [carriage return] ')
      .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F]/g, '');
    if (clean === previous) continue;
    previous = clean;
    if (!clean.trim() && index > 2 && index < raw.length - 3) continue;
    const priority = (IMPORTANT.test(clean) ? 100 : 0) + (SUMMARY.test(clean) ? 70 : 0)
      + (index < 3 ? 60 - index : 0) + (index >= raw.length - 4 ? 80 : 0);
    selected.push({ line: index + 1, text: clean, normalized: clean !== raw[index], priority });
  }
  return { totalLines: raw.length, candidates: selected };
}

function preview(evidence, maxChars) {
  budget(maxChars);
  const out = {
    untrusted: true, id: evidence.id, tool: prefix(String(evidence.tool ?? ''), 80),
    callId: prefix(String(evidence.callId ?? ''), 64), exitCode: evidence.exitCode,
    timedOut: evidence.timedOut, isError: evidence.isError ?? false, rawChars: evidence.rawChars, totalLines: evidence.totalLines,
    omittedLines: evidence.totalLines, truncated: true, lines: [],
  };
  if (evidence.duplicateOf) out.duplicateOf = evidence.duplicateOf;
  // Status and evidence ID survive even the smallest supported budget.
  for (const key of ['callId', 'tool', 'rawChars', 'totalLines']) {
    if (JSON.stringify(out).length > maxChars - 50) delete out[key];
  }
  if (JSON.stringify(out).length > maxChars && out.duplicateOf) {
    delete out.duplicateOf;
    out.duplicate = true;
  }
  const candidates = evidence.duplicateOf ? [] : [...(evidence.candidates ?? evidence.lines ?? [])];
  candidates.sort((a, b) => (b.priority ?? (IMPORTANT.test(b.text) ? 100 : 0))
    - (a.priority ?? (IMPORTANT.test(a.text) ? 100 : 0)) || a.line - b.line);
  const available = maxChars - JSON.stringify(out).length;
  const perLine = Math.max(32, Math.min(900, Math.floor(available / Math.min(8, candidates.length || 1))));
  for (const candidate of candidates) {
    if (out.lines.length >= 64) break;
    if (JSON.stringify({ ...out, lines: [...out.lines, { line: candidate.line, text: '' }] }).length > maxChars) break;
    let low = 0;
    let high = Math.min(candidate.text.length, perLine);
    let fitted = null;
    while (low <= high) {
      const middle = Math.floor((low + high) / 2);
      const entry = { line: candidate.line, text: excerpt(candidate.text, middle) };
      if (entry.text !== candidate.text || candidate.excerpt) entry.excerpt = true;
      if (candidate.normalized) entry.normalized = true;
      const trial = { ...out, lines: [...out.lines, entry] };
      if (JSON.stringify(trial).length <= maxChars) {
        fitted = entry;
        low = middle + 1;
      } else high = middle - 1;
    }
    if (fitted && (fitted.text.length >= 20 || fitted.text === candidate.text)) out.lines.push(fitted);
  }
  out.lines.sort((a, b) => a.line - b.line);
  out.omittedLines = Math.max(0, evidence.totalLines - out.lines.length);
  out.truncated = out.omittedLines > 0 || out.lines.some(line => line.excerpt);
  const context = JSON.stringify(out);
  if (context.length > maxChars) throw new Error('Evidence metadata exceeds the context budget');
  return { context, lines: out.lines, omittedLines: out.omittedLines, truncated: out.truncated };
}

/** Render untrusted evidence as bounded JSON. It never infers task success. */
export function toContext(evidence, { maxChars = evidence.maxChars ?? 6000 } = {}) {
  return preview(evidence, maxChars).context;
}

export const render = toContext;

/** Immutable raw evidence plus a bounded, source-addressable terminal view. */
export class EvidenceStore {
  constructor({ directory, maxChars = 6000 } = {}) {
    if (typeof directory !== 'string' || !directory) throw new TypeError('directory is required');
    this.directory = resolve(directory);
    this.maxChars = budget(maxChars);
  }

  path(id) {
    if (typeof id !== 'string' || !ID.test(id)) throw new TypeError('Invalid evidence ID');
    return join(this.directory, `${id}.json`);
  }

  async load(id) {
    const path = this.path(id);
    const stat = await lstat(path);
    if (!stat.isFile() || stat.isSymbolicLink()) throw new Error('Evidence must be a regular file');
    const record = JSON.parse(await readFile(path, 'utf8'));
    if (record.version !== 1 || typeof record.text !== 'string' || hash(record.text) !== id) {
      throw new Error('Evidence integrity check failed');
    }
    return record.text;
  }

  async capture({ tool, callId = '', text, exitCode = null, timedOut = false, isError = false }) {
    if (typeof text !== 'string' || typeof tool !== 'string' || typeof callId !== 'string') {
      throw new TypeError('tool, callId and text must be strings');
    }
    if (exitCode !== null && !Number.isSafeInteger(exitCode)) throw new TypeError('Invalid exitCode');
    if (typeof timedOut !== 'boolean') throw new TypeError('Invalid timedOut');
    if (typeof isError !== 'boolean') throw new TypeError('Invalid isError');
    await mkdir(this.directory, { recursive: true });
    const id = hash(text);
    let duplicateOf = null;
    const target = this.path(id);
    const lock = join(this.directory, `.publish-${id}.lock`);
    const temporary = join(this.directory, `.pending-${randomUUID()}.json`);
    let owned = false;
    let pending = false;
    try {
      // All publishers serialize on this content ID. Atomic rename then exposes only a
      // complete file, including on Windows volumes where hardlink creation is denied.
      // A crashed publisher leaves its lock for explicit reconciliation, never guessing
      // that another process is dead and replacing a possibly live archive.
      for (let attempt = 0; attempt < 250; attempt++) {
        try { await mkdir(lock); owned = true; break; }
        catch (error) {
          if (error.code !== 'EEXIST') throw error;
          try {
            if (await this.load(id) !== text) throw new Error('Evidence content conflict');
            duplicateOf = id;
            break;
          } catch (readError) { if (readError.code !== 'ENOENT') throw readError; }
          await delay(20);
        }
      }
      if (!owned && !duplicateOf) throw new Error(`Evidence publication pending: ${id}; reconcile its publication lock before retrying`);
      if (owned) {
        try {
          if (await this.load(id) !== text) throw new Error('Evidence content conflict');
          duplicateOf = id;
        } catch (error) {
          if (error.code !== 'ENOENT') throw error;
          pending = true;
          await writeFile(temporary, JSON.stringify({ version: 1, text }), { flag: 'wx', mode: 0o600 });
          await rename(temporary, target);
          pending = false;
        }
      }
    } finally {
      try {
        if (pending) await unlink(temporary).catch(error => { if (error.code !== 'ENOENT') throw error; });
      } finally { if (owned) await rmdir(lock); }
    }
    const { totalLines, candidates } = displayLines(text);
    const evidence = {
      id, tool, callId, exitCode, timedOut, isError, rawChars: text.length, totalLines,
      duplicateOf, maxChars: this.maxChars,
    };
    const view = preview({ ...evidence, candidates }, this.maxChars);
    return { ...evidence, ...view, shownChars: view.context.length };
  }

  toContext(evidence, options = {}) {
    return toContext(evidence, { maxChars: this.maxChars, ...options });
  }

  /** Read original lines, with a continuation for long lines; no ANSI stripping. */
  async read(id, { start = 1, count = 80, offset = 0, maxChars = this.maxChars } = {}) {
    budget(maxChars);
    if (!Number.isSafeInteger(start) || start < 1 || !Number.isInteger(count) || count < 1 || count > 200
      || !Number.isSafeInteger(offset) || offset < 0) throw new RangeError('Invalid evidence range');
    const raw = await this.load(id);
    const source = raw === '' ? [] : raw.split('\n');
    if (start > source.length + 1 || (start <= source.length && offset > source[start - 1].length)
      || (start > source.length && offset !== 0)) throw new RangeError('Evidence range is outside the output');
    const out = { untrusted: true, id, totalLines: source.length, lines: [], next: null };
    for (let index = start - 1; index < Math.min(source.length, start - 1 + count); index++) {
      const from = index === start - 1 ? offset : 0;
      const text = source[index].slice(from);
      let low = 0;
      let high = text.length;
      let selected = null;
      while (low <= high) {
        const middle = Math.floor((low + high) / 2);
        const fragment = prefix(text, middle);
        const complete = fragment.length === text.length;
        const next = complete ? (index + 1 < source.length ? { start: index + 2, offset: 0 } : null)
          : { start: index + 1, offset: from + fragment.length };
        const entry = { line: index + 1, offset: from, text: fragment, complete };
        if (JSON.stringify({ ...out, lines: [...out.lines, entry], next }).length <= maxChars) {
          selected = { entry, next };
          low = middle + 1;
        } else high = middle - 1;
      }
      if (!selected || (!selected.entry.complete && selected.entry.text.length === 0)) {
        out.next = { start: index + 1, offset: from };
        break;
      }
      out.lines.push(selected.entry);
      out.next = selected.next;
      if (!selected.entry.complete) break;
    }
    const context = JSON.stringify(out);
    if (context.length > maxChars) throw new Error('Evidence range metadata exceeds the context budget');
    return { ...out, context, shownChars: context.length, truncated: out.next !== null };
  }
}
