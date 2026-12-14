import {createHash} from 'node:crypto';
import {createDelivery, FROZEN_SOURCE} from './baseline.mjs';

export const modes = Object.freeze(['full', 'focus', 'changes', 'reference']);
export const families = Object.freeze(['inspect', 'check', 'diagnose', 'other']);
const diagnostic = /\b(?:error|warning|exception|traceback|failed|failure|expected|actual|mismatch|missing|passed|score|threshold|similarity)\b/i;
const metric = /^\s*(?:\[L\d+\]\s*)?([A-Za-z][A-Za-z _-]{1,38})\s*[:=]\s*(-?\d+(?:\.\d+)?(?:e[-+]?\d+)?%?)\s*$/i;
const hash = text => createHash('sha256').update(text).digest('hex');

export function makePolicy(host, rules, trainedOn, {stage='candidate', parent=null, validatedOn=[]}={}) {
  if (typeof host !== 'string' || !host.trim() || host.length > 128 ||
      !rules || typeof rules !== 'object' || Array.isArray(rules) ||
      Object.keys(rules).some(k => !families.includes(k)) ||
      Object.values(rules).some(v => !modes.includes(v))) throw new TypeError('Invalid host or filter rules');
  if (![trainedOn, validatedOn].every(list => Array.isArray(list) && list.every(x => typeof x === 'string' && x.length > 0)) ||
      trainedOn.some(id => validatedOn.includes(id)) ||
      !['candidate','active'].includes(stage) || (parent !== null && !/^[a-f0-9]{64}$/.test(parent))) {
    throw new TypeError('Invalid policy identity or lineage');
  }
  const ordered = Object.fromEntries(families.filter(k => Object.hasOwn(rules,k)).map(k => [k,rules[k]]));
  const data = {version:1, baseline:FROZEN_SOURCE, host, stage, parent,
    trainedOn:[...new Set(trainedOn)].sort(), validatedOn:[...new Set(validatedOn)].sort(), rules:ordered};
  return {...data, id:hash(JSON.stringify(data))};
}

export function checked(policy) {
  const value = makePolicy(policy.host, policy.rules, policy.trainedOn, policy);
  if (value.id !== policy.id || value.baseline !== policy.baseline || value.version !== policy.version) {
    throw new Error('Invalid policy digest, baseline or schema');
  }
  return value;
}

function family(view) {
  if (view.exitCode != null && view.exitCode !== 0 || view.stderr && diagnostic.test(view.stderr)) return 'diagnose';
  if (['test','build'].includes(view.category) || /\b(score|threshold|passed|similarity|tests?)\b/i.test(view.stdout.slice(-320))) return 'check';
  if (['listing','read','search','diff'].includes(view.category) || ['read','grep','glob'].includes(view.tool)) return 'inspect';
  return 'other';
}

function focus(text) {
  if (text.length <= 320) return text;
  const lines = text.split('\n');
  const matches = lines.flatMap((line,i) => diagnostic.test(line) ? [i] : []);
  const selected = [...new Set([0,1,...matches.slice(0,2),...matches.slice(-2),lines.length-2,lines.length-1])]
    .filter(i => i >= 0 && i < lines.length).sort((a,b) => a-b);
  const snippet = selected.map(i => {
    const line = lines[i];
    return line.length > 200 ? line.slice(0,126) + ' … ' + line.slice(-60) : line;
  }).join('\n');
  if (snippet === text) return text;
  const result = '[excerpt; full receipt by ID]\n' + snippet;
  return result.length < text.length ? result : text;
}

function metrics(text) {
  const values = new Map(), seen = new Set();
  for (const line of text.split('\n')) {
    const match = metric.exec(line);
    if (!match) continue;
    const name = match[1].trim();
    if (seen.has(name)) values.delete(name);
    else values.set(name,match[2]);
    seen.add(name);
  }
  return values;
}

// Only compare nonempty, identical native invocations. For adapters without an
// invocation key, exact duplicate detection still uses the raw stream digest.
export function describe(view, raw, history) {
  const invocation = raw.sourceKey ?? (raw.command ? hash(raw.tool + '\0' + raw.command) : null);
  const digest = hash(JSON.stringify([raw.tool,view.category,raw.exitCode,raw.complete,raw.stdout,raw.stderr]));
  const prior = history.findLast(p => invocation && p.invocation === invocation);
  const same = history.findLast(p => digest === p.digest);
  return {view, kind:family(view), prior, same, record:{id:view.id,invocation,digest,stdout:view.stdout}};
}

export function project(mode, {view,prior,same}) {
  const original = {stdout:view.stdout,stderr:view.stderr};
  if (mode === 'full' || view.complete === false) return original;
  if (mode === 'reference' || mode === 'changes' && same) {
    if (!same || !view.stdout || view.stdout.length < 75) return original;
    return {...original,stdout:'[same output as ' + same.id + '; full receipt by ID]'};
  }
  if (mode === 'focus') return {...original, stdout:focus(view.stdout)};
  if (mode !== 'changes') throw new TypeError('Unknown display mode');
  if (!prior || !view.stdout) return original;
  const old = new Set(prior.stdout.split('\n'));
  const changed = view.stdout.split('\n').filter(line => line.trim() && !old.has(line));
  // Older displays may themselves contain excerpts. Absence from a view is
  // never labelled as a deletion or as evidence of no environmental change.
  if (!changed.length) return original;
  const before = metrics(prior.stdout), now = metrics(view.stdout);
  const comparisons = [...now].filter(([key,v]) => before.has(key) && before.get(key) !== v)
    .slice(0,3).map(([k,v]) => k + ': ' + before.get(k) + ' -> ' + v);
  const excerpt = '[compared with ' + prior.id + '; full receipt by ID]\n' +
    [...comparisons,focus(changed.join('\n'))].filter(Boolean).join('\n');
  return excerpt.length < view.stdout.length ? {...original,stdout:excerpt} : original;
}

// One instance per task. Policy is pinned at construction. A discarded
// message must not teach a later display that the previous one was delivered.
export function createFilter({host, policy=null, trial=false, allowTransfer=false, taskId, onView}={}) {
  if (typeof host !== 'string' || !host.trim()) throw new TypeError('Expected host identifier');
  const pinned = policy && checked(policy);
  if (pinned && (pinned.host !== host && !(trial && allowTransfer) ||
      pinned.stage !== 'active' && !trial)) throw new Error('Policy not admitted for this host or stage');
  if (pinned && (typeof taskId !== 'string' || !taskId.trim() || [...pinned.trainedOn,...pinned.validatedOn].includes(taskId))) {
    throw new Error('Expected a new task identity for this policy');
  }
  let history = [], draft;
  const delivery = createDelivery({project(view,raw) {
    const context = describe(view,raw,draft);
    const mode = pinned?.rules[context.kind] ?? 'full';
    const rendered = project(mode,context);
    draft.push(context.record);
    if (draft.length > 6) draft.shift();
    onView?.({context,mode,rendered});
    return rendered;
  }});
  function prepare(receipts) {
    if (draft) throw new Error('Settle the pending batch');
    draft = [...history];
    let batch;
    try { batch = delivery.prepare(receipts); }
    catch (error) { draft = undefined; throw error; }
    let settled = false;
    function finish(accept) {
      if (settled) return;
      if (accept) { batch.commit(); history = draft; } else batch.discard();
      draft = undefined;
      settled = true;
    }
    return {text:batch.text,commit:() => finish(true),discard:() => finish(false)};
  }
  return {prepare, observe(receipts) { const batch = prepare(receipts); batch.commit(); return batch.text; },
    recall:delivery.recall, resetContext() { delivery.resetContext(); history=[]; }};
}
