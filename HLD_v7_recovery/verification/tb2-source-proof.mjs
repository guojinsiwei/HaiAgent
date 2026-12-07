import { createHash } from 'node:crypto';
import { readFileSync, realpathSync, writeFileSync } from 'node:fs';
import { register } from 'node:module';
import { join, basename } from 'node:path';
import { fileURLToPath } from 'node:url';
import { isMainThread } from 'node:worker_threads';

const digest = bytes => createHash('sha256').update(bytes).digest('hex');
const required = ['plugin.mjs', 'full-task.mjs', 'outcome-recovery.mjs'];
let state;

if (isMainThread) {
  const base = fileURLToPath(new URL('.', import.meta.url));
  const lock = JSON.parse(readFileSync(join(base, 'pilot-source-lock.json'), 'utf8'));
  const root = realpathSync(lock.src);
  for (const [name, hash] of Object.entries(lock.sources)) {
    if (digest(readFileSync(join(root, name))) !== hash) throw Error('Candidate file drift: ' + name);
  }
  register(import.meta.url, {data: {root, lock, receipt: join(process.env.PAIRED_AUDIT_DIR, 'loaded-candidate.json')}});
}

export function initialize(data) {
  state = {...data, seen: {}};
}

export async function load(url, context, nextLoad) {
  const result = await nextLoad(url, context);
  if (!url.startsWith('file:')) return result;
  const path = fileURLToPath(url);
  const name = basename(path);
  if (!required.includes(name) || path !== join(state.root, name) || state.seen[name]) return result;
  const hash = digest(result.source);
  if (hash !== state.lock.sources[name]) throw Error('DSH loaded unexpected source: ' + name);
  state.seen[name] = hash;
  if (required.every(key => state.seen[key])) {
    writeFileSync(state.receipt, JSON.stringify({method: state.lock.method, loaded: state.seen, pid: process.pid}), {flag:'wx'});
  }
  return result;
}
