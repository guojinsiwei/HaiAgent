import {createHash} from 'node:crypto';
import {FROZEN_SOURCE} from './baseline.mjs';
import {createWireDelivery} from './wire.mjs';
import {bodyModes,projectBody} from './projections.mjs';
import {supplements} from './supplement.mjs';

export const modes = Object.freeze([...bodyModes,'fold+paths','fold+symbols','fold+numbers']);
export const families = Object.freeze(['inspect', 'check', 'diagnose', 'other']);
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
  const data = {version:2, baseline:FROZEN_SOURCE, host, stage, parent,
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

const diagnostic = /\b(error|warning|exception|failed|failure|expected|actual|mismatch|missing|passed)\b/i;
function family(view) {
  if (view.exitCode != null && view.exitCode !== 0 || view.stderr && diagnostic.test(view.stderr)) return 'diagnose';
  if (['test','build'].includes(view.category) || /\b(score|threshold|passed|similarity|tests?)\b/i.test(view.stdout.slice(-320))) return 'check';
  if (['listing','read','search','diff'].includes(view.category) || ['read','grep','glob'].includes(view.tool)) return 'inspect';
  return 'other';
}

export function describe(view,raw) {
  let extra;
  return {view,kind:family(view),extra() { return extra ??= supplements(view,raw); }};
}

export function project(mode,context) {
  if (bodyModes.includes(mode)) return projectBody(mode,context.view);
  if (!modes.includes(mode)) throw new TypeError('Invalid display mode');
  const lines = context.extra()[mode.slice(5)];
  if (!lines.length) return projectBody('fold',context.view);
  return {stdout:context.view.stdout + '\n[additional excerpts of this receipt]\n' + lines.join('\n'),
    stderr:context.view.stderr};
}

// One instance per task. A policy revision takes effect on a new task only.
export function createFilter({host, policy=null, trial=false, allowTransfer=false, taskId, onView}={}) {
  if (typeof host !== 'string' || !host.trim()) throw new TypeError('Expected host identifier');
  const pinned = policy && checked(policy);
  if (pinned && (pinned.host !== host && !(trial && allowTransfer) ||
      pinned.stage !== 'active' && !trial)) throw new Error('Policy not admitted for this host or stage');
  if (pinned && (typeof taskId !== 'string' || !taskId.trim() || [...pinned.trainedOn,...pinned.validatedOn].includes(taskId))) {
    throw new Error('Expected a new task identity for this policy');
  }
  return createWireDelivery({project(view,raw) {
    const context = describe(view,raw);
    const mode = pinned?.rules[context.kind] ?? 'full';
    const rendered = project(mode,context);
    onView?.({context,mode,rendered});
    return rendered;
  }});
}
