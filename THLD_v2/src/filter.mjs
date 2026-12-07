import { digest, stableJson, boundedList, integer } from './util.mjs';
import { mkdirSync, readFileSync, writeFileSync, existsSync } from 'node:fs';
import { join, resolve } from 'node:path';

const ANSI = /\x1b\[[0-?]*[ -/]*[@-~]/g;
const SECRET = /((?:api[_-]?key|authorization|token|password|secret)\s*[:=]\s*)([^\s,;]+)/ig;
const PATH = /(?:^|\s)((?:\.?\.?\/|\/)[\w.@+\-\/]+(?:\.[\w+\-]+)?)(?=[:\s,]|$)/g;
const ERROR = /\b(error|exception|failed|failure|fatal|panic|traceback|segmentation fault|assertion)\b|(?:Assertion|Type|Value|Runtime|Import|ModuleNotFound|Key|Index|Attribute)Error/i;
const WARNING = /\b(warn(?:ing)?|deprecated|retrying)\b/i;
const TEST = /\b(\d+)\s+(passed|failed|skipped|errors?|tests?)\b/ig;
const TEST_LINE = /\b\d+\s+(?:passed|failed|skipped|errors?|tests?)\b/i;
const EXIT = /(?:exit(?:ed)?(?:\s+with)?(?:\s+code)?|status)\s*[:=]?\s*(-?\d+)/i;
const PORT = /(?:127\.0\.0\.1|localhost|0\.0\.0\.0):\d{2,5}|\bport\s+\d{2,5}\b/ig;
const MUTATION = /(?:^|[;&|]\s*)(?:sed\s+-i|perl\s+-pi|cp|mv|rm|mkdir|touch|chmod|chown|git\s+(?:apply|checkout|restore|commit)|apply_patch|patch|tee|cat\s+>|pip\S*\s+install|npm\s+(?:install|ci)|apt(?:-get)?\s+install|systemctl\s+(?:start|restart)|nohup\s+)/i;

export const cleanText = value => String(value ?? '').replace(ANSI, '').replace(/\r\n?/g, '\n').replace(SECRET, '$1[REDACTED]');

/** Remove wrappers which cannot change the information supplied by a completed command. */
export function canonicalCommand(value) {
  let text = String(value ?? '').trim().replace(/\s+/g, ' ');
  text = text.replace(/^(?:\/usr\/bin\/)?time(?:\s+(?:(?:-f|--format)\s+(?:"[^"]*"|'[^']*'|\S+)|-[a-zA-Z]+|--\S+))*\s+/, '');
  text = text.replace(/^timeout\s+\d+(?:\.\d+)?[smhd]?\s+/, '');
  for (;;) {
    const prior = text;
    text = text.replace(/\s+2>&1\s*$/, '').replace(/\s+\|\s*(?:cat|tee\s+\/dev\/null)\s*$/, '').replace(/\s+(?:>|>>)\s+\/tmp\/[\w.\-]+\s*$/, '').trim();
    if (prior === text) break;
  }
  return text;
}

export function actionIdentity(tool, args = {}, cwd = '.') {
  const copied = { ...args };
  for (const key of ['command', 'cmd', 'script']) if (typeof copied[key] === 'string') copied[key] = canonicalCommand(copied[key]);
  delete copied.timeout;
  delete copied.timeoutMs;
  return digest({ tool, cwd, args: copied }).slice(0, 24);
}

export function mutationReason(tool, args = {}) {
  if (['write', 'edit', 'apply_patch', 'move', 'remove'].includes(tool)) return `tool:${tool}`;
  const command = args.command ?? args.cmd ?? args.script;
  if (typeof command !== 'string') return null;
  const executable = command.match(MUTATION);
  if (executable) return `command:${executable[0].trim()}`;
  if (hasShellRedirection(command)) return 'shell-redirection';
  const api = command.match(/\b(?:write_text|write_bytes|torch\.save|json\.dump|pickle\.dump)\s*\(|\bopen\s*\([^)]*,\s*['"][wax+]/);
  return api ? `write-api:${api[0].slice(0, 40)}` : null;
}

export const mutatesWorkspace = (tool, args = {}) => mutationReason(tool, args) !== null;

function hasShellRedirection(command) {
  const marker = command.indexOf('<<');
  if (marker >= 0) {
    const newline = command.indexOf('\n', marker);
    command = newline >= 0 ? command.slice(0, newline) : command.slice(0, marker);
  }
  let quote = null, escaped = false;
  for (let index = 0; index < command.length; index++) {
    const char = command[index];
    if (escaped) { escaped = false; continue; }
    if (char === '\\') { escaped = true; continue; }
    if (quote) { if (char === quote) quote = null; continue; }
    if (char === "'" || char === '"') { quote = char; continue; }
    if (char !== '>') continue;
    const previous = command[index - 1] ?? '';
    const next = command[index + 1] ?? '';
    if (previous === '-' || previous === '=' || next === '=' || next === '&') continue;
    return true;
  }
  return false;
}

function testFacts(text) {
  const totals = {};
  for (const match of text.matchAll(TEST)) totals[match[2].toLowerCase()] = Number(match[1]);
  const unittest = text.match(/Ran\s+(\d+)\s+tests?.*?\n(OK|FAILED(?:\s*\([^)]*\))?)/is);
  if (unittest) {
    totals.tests = Number(unittest[1]);
    totals[unittest[2].startsWith('OK') ? 'passed' : 'failed'] ??= unittest[2].startsWith('OK') ? Number(unittest[1]) : 1;
  }
  return totals;
}

function salientLines(lines, max) {
  const candidates = lines.filter(line => ERROR.test(line) || WARNING.test(line) || TEST_LINE.test(line) || /\b(?:PASS|FAIL|OK)\b/.test(line));
  return boundedList([...candidates.slice(0, Math.ceil(max / 2)), ...candidates.slice(-Math.floor(max / 2))], max);
}

export class EvidenceVault {
  #values = new Map();
  constructor({ directory = null } = {}) {
    this.directory = directory ? resolve(directory) : null;
    if (this.directory) mkdirSync(this.directory, { recursive: true });
  }
  #paths(id) { return { raw: join(this.directory, `${id}.txt`), metadata: join(this.directory, `${id}.json`) }; }
  put(raw, metadata = {}) {
    const text = cleanText(raw);
    const id = `ev-${digest(text).slice(0, 16)}`;
    const existing = this.#values.get(id);
    if (existing && existing.raw !== text) throw new Error('evidence digest collision');
    this.#values.set(id, { id, raw: text, metadata: { ...metadata } });
    if (this.directory) {
      const paths = this.#paths(id);
      if (!existsSync(paths.raw)) writeFileSync(paths.raw, text, { encoding: 'utf8', flag: 'wx' });
      if (!existsSync(paths.metadata)) writeFileSync(paths.metadata, JSON.stringify({ id, metadata }, null, 2), { encoding: 'utf8', flag: 'wx' });
    }
    return id;
  }
  #load(id) {
    if (this.#values.has(id) || !this.directory) return this.#values.get(id);
    const paths = this.#paths(id);
    if (!existsSync(paths.raw) || !existsSync(paths.metadata)) return undefined;
    const meta = JSON.parse(readFileSync(paths.metadata, 'utf8'));
    const item = { id, raw: readFileSync(paths.raw, 'utf8'), metadata: meta.metadata ?? {} };
    this.#values.set(id, item);
    return item;
  }
  has(id) { return Boolean(this.#load(id)); }
  metadata(id) { return structuredClone(this.#load(id)?.metadata); }
  read(id, { start = 1, count = 80 } = {}) {
    integer(start, { min: 1, label: 'start' });
    integer(count, { min: 1, max: 200, label: 'count' });
    const item = this.#load(id);
    if (!item) throw new Error(`unknown evidence ${id}`);
    const lines = item.raw.split('\n');
    return lines.slice(start - 1, start - 1 + count).map((line, i) => `${start + i}: ${line}`).join('\n');
  }
  export() { return [...this.#values.values()].map(row => ({ ...row, metadata: { ...row.metadata } })); }
}

export class TerminalSieve {
  constructor({ vault = new EvidenceVault(), maxFacts = 16, maxSalient = 12, previewChars = 900, previous = null } = {}) {
    this.vault = vault;
    this.maxFacts = integer(maxFacts, { min: 4, max: 64, label: 'maxFacts' });
    this.maxSalient = integer(maxSalient, { min: 2, max: 32, label: 'maxSalient' });
    this.previewChars = integer(previewChars, { min: 256, max: 8000, label: 'previewChars' });
    this.previous = previous;
  }

  observe({ tool, args = {}, cwd = '.', text = '', isError = false, exitCode = null, timedOut = false, durationMs = null }) {
    const raw = cleanText(text);
    const evidence = this.vault.put(raw, { tool, cwd, exitCode, isError, timedOut, durationMs });
    const lines = raw.split('\n').filter(Boolean);
    const errors = boundedList(lines.filter(line => ERROR.test(line)).map(line => line.slice(0, 500)), this.maxFacts);
    const warnings = boundedList(lines.filter(line => WARNING.test(line)).map(line => line.slice(0, 500)), Math.min(6, this.maxFacts));
    const paths = boundedList([...raw.matchAll(PATH)].map(match => match[1]), this.maxFacts);
    const ports = boundedList([...raw.matchAll(PORT)].map(match => match[0]), 8);
    const tests = testFacts(raw);
    const inferredExit = exitCode ?? Number(raw.match(EXIT)?.[1]);
    const effectiveExit = Number.isInteger(inferredExit) ? inferredExit : null;
    const facts = {
      outcome: timedOut ? 'timeout' : isError || (effectiveExit !== null && effectiveExit !== 0) ? 'error' : 'ok',
      exitCode: effectiveExit,
      tests,
      errors,
      warnings,
      paths,
      endpoints: ports,
      lines: lines.length,
      bytes: Buffer.byteLength(raw)
    };
    const factDigest = digest(facts).slice(0, 20);
    const changed = !this.previous || this.previous.factDigest !== factDigest;
    const frame = Object.freeze({
      id: `frame-${digest({ evidence, tool, args, cwd, effectiveExit }).slice(0, 16)}`,
      evidence,
      action: actionIdentity(tool, args, cwd),
      tool,
      cwd,
      factDigest,
      changed,
      mutating: mutatesWorkspace(tool, args),
      facts,
      salient: salientLines(lines, this.maxSalient),
      preview: raw.length <= this.previewChars ? raw : `${raw.slice(0, this.previewChars)}\n… [full output: ${evidence}]`
    });
    this.previous = frame;
    return frame;
  }

  render(frame) {
    return stableJson({
      observation: frame.id,
      evidence: frame.evidence,
      outcome: frame.facts.outcome,
      exitCode: frame.facts.exitCode,
      changed: frame.changed,
      tests: frame.facts.tests,
      errors: frame.facts.errors,
      warnings: frame.facts.warnings,
      paths: frame.facts.paths,
      endpoints: frame.facts.endpoints,
      salient: frame.salient,
      preview: frame.preview
    });
  }
}
