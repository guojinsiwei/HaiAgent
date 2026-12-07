import { digest, exactObject, nonempty, stableJson } from './util.mjs';

const STATUSES = new Set(['pending', 'active', 'done', 'blocked']);

export class GoalLedger {
  #items = new Map();
  #next = 1;
  constructor(task, state = null) {
    this.task = nonempty(task, 'task', 100000);
    if (state) {
      if (!Array.isArray(state.items) || !Number.isSafeInteger(state.next) || state.next < 1) throw new Error('invalid goal snapshot');
      for (const item of state.items) {
        if (!item || typeof item !== 'object' || typeof item.id !== 'string' || this.#items.has(item.id) || !STATUSES.has(item.status) || !Array.isArray(item.requires) || !Array.isArray(item.evidence)) throw new Error('invalid goal snapshot item');
        this.#items.set(item.id, Object.freeze(structuredClone(item)));
      }
      const root = this.#items.get('G0');
      if (!root?.root || root.text !== this.task || root.parent !== null) throw new Error('goal snapshot changed original task');
      if ([...this.#items.values()].some(item => item.requires.some(id => !this.#items.has(id)))) throw new Error('goal snapshot has unknown dependency');
      const visiting = new Set(), visited = new Set();
      const visit = id => {
        if (visiting.has(id)) throw new Error('goal snapshot has cyclic dependencies');
        if (visited.has(id)) return;
        visiting.add(id);
        for (const dependency of this.#items.get(id).requires) visit(dependency);
        visiting.delete(id); visited.add(id);
      };
      for (const id of this.#items.keys()) visit(id);
      this.#next = state.next;
    } else this.#items.set('G0', Object.freeze({ id: 'G0', parent: null, text: this.task, requires: [], status: 'active', evidence: [], revision: 0, root: true }));
  }
  get(id) { const value = this.#items.get(id); return value && structuredClone(value); }
  list() { return [...this.#items.values()].map(value => structuredClone(value)); }
  pending() { return this.list().filter(goal => goal.status === 'pending' || goal.status === 'active'); }

  revise(operations, evidenceExists = () => true) {
    if (!Array.isArray(operations) || operations.length > 16) throw new TypeError('goal revision needs at most 16 operations');
    const draft = new Map([...this.#items].map(([id, value]) => [id, structuredClone(value)]));
    let next = this.#next;
    const changed = new Set();
    for (const operation of operations) {
      if (!operation || typeof operation !== 'object' || Array.isArray(operation)) throw new TypeError('invalid goal operation');
      if (operation.op === 'add') {
        exactObject(operation, ['op', 'parent', 'text', 'requires'], 'add goal');
        const parent = draft.get(operation.parent);
        if (!parent) throw new Error('unknown goal parent');
        nonempty(operation.text, 'goal text', 2000);
        if (!Array.isArray(operation.requires) || operation.requires.some(id => !draft.has(id))) throw new Error('unknown goal dependency');
        const id = `G${next++}`;
        draft.set(id, { id, parent: parent.id, text: operation.text.trim(), requires: [...new Set(operation.requires)], status: 'pending', evidence: [], revision: 0, root: false });
        changed.add(id);
      } else if (operation.op === 'status') {
        exactObject(operation, ['op', 'id', 'status', 'evidence'], 'goal status');
        const goal = draft.get(operation.id);
        if (!goal || goal.root && operation.status === 'blocked') throw new Error('invalid goal status target');
        if (!STATUSES.has(operation.status)) throw new Error('invalid goal status');
        if (!Array.isArray(operation.evidence) || operation.evidence.some(id => typeof id !== 'string' || !evidenceExists(id))) throw new Error('goal cites unknown evidence');
        if (operation.status === 'done' && !operation.evidence.length) throw new Error('completed goal requires evidence');
        goal.status = operation.status;
        goal.evidence = [...new Set(operation.evidence)];
        goal.revision++;
        changed.add(goal.id);
      } else if (operation.op === 'dependencies') {
        exactObject(operation, ['op', 'id', 'requires'], 'goal dependencies');
        const goal = draft.get(operation.id);
        if (!goal || goal.root || !Array.isArray(operation.requires) || operation.requires.some(id => !draft.has(id) || id === goal.id)) throw new Error('invalid goal dependencies');
        goal.requires = [...new Set(operation.requires)];
        goal.status = goal.status === 'done' ? 'pending' : goal.status;
        goal.evidence = [];
        goal.revision++;
        changed.add(goal.id);
      } else throw new Error(`unknown goal operation ${operation.op}`);
    }
    const visiting = new Set(), visited = new Set();
    const visit = id => {
      if (visiting.has(id)) throw new Error('cyclic goal dependencies');
      if (visited.has(id)) return;
      visiting.add(id);
      for (const dependency of draft.get(id).requires) visit(dependency);
      visiting.delete(id); visited.add(id);
    };
    for (const id of draft.keys()) visit(id);
    for (const goal of draft.values()) {
      if (goal.status === 'done' && goal.requires.some(id => draft.get(id).status !== 'done')) {
        goal.status = 'pending'; goal.evidence = []; goal.revision++; changed.add(goal.id);
      }
      Object.freeze(goal);
    }
    this.#items = draft; this.#next = next;
    return [...changed];
  }

  invalidateByEvidence(ids) {
    const invalid = new Set(ids);
    const changed = [];
    for (const [id, frozen] of this.#items) if (frozen.evidence.some(e => invalid.has(e))) {
      const goal = { ...frozen, status: 'pending', evidence: [], revision: frozen.revision + 1 };
      this.#items.set(id, Object.freeze(goal)); changed.push(id);
    }
    return changed;
  }
  snapshot() { return { next: this.#next, items: this.list() }; }
}

export class ArtifactLedger {
  #items = new Map();
  #clock = 0;
  constructor(state = null) {
    if (!state) return;
    if (!Array.isArray(state.items) || !Number.isSafeInteger(state.clock) || state.clock < 0) throw new Error('invalid artifact snapshot');
    for (const item of state.items) {
      if (!item || typeof item.key !== 'string' || !Number.isSafeInteger(item.version) || item.version < 0 || typeof item.confirmed !== 'boolean' || this.#items.has(item.key)) throw new Error('invalid artifact snapshot item');
      this.#items.set(item.key, Object.freeze(structuredClone(item)));
    }
    this.#clock = state.clock;
  }
  noteCandidate(keys, evidence, fingerprint = null) {
    const changed = [];
    for (const key of [...new Set(keys)].filter(Boolean).sort()) {
      const prior = this.#items.get(key) ?? { key, version: 0, confirmed: true, evidence: [] };
      if (fingerprint && prior.fingerprint === fingerprint) continue;
      const next = Object.freeze({ ...prior, version: prior.version + 1, confirmed: false, evidence: evidence ? [evidence] : [], fingerprint, clock: ++this.#clock });
      this.#items.set(key, next); changed.push(structuredClone(next));
    }
    return changed;
  }
  confirm(keys, evidence) {
    for (const key of [...new Set(keys)].filter(Boolean)) {
      const prior = this.#items.get(key) ?? { key, version: 0, evidence: [], clock: ++this.#clock };
      this.#items.set(key, Object.freeze({ ...prior, confirmed: true, evidence: [...new Set([...prior.evidence, evidence].filter(Boolean))] }));
    }
  }
  list() { return [...this.#items.values()].map(value => structuredClone(value)); }
  worldKey() { return digest(this.list().map(({ key, version, confirmed }) => ({ key, version, confirmed }))).slice(0, 20); }
  snapshot() { return { clock: this.#clock, items: this.list() }; }
}

export class HypothesisLedger {
  #routes = new Map();
  #experiments = new Map();
  #next = 1;
  constructor(state = null) {
    if (!state) return;
    if (!Array.isArray(state.routes) || !Array.isArray(state.experiments) || !Number.isSafeInteger(state.next) || state.next < 1) throw new Error('invalid hypothesis snapshot');
    for (const route of state.routes) {
      if (!route || typeof route.id !== 'string' || this.#routes.has(route.id) || !Array.isArray(route.observations)) throw new Error('invalid route snapshot');
      this.#routes.set(route.id, Object.freeze(structuredClone(route)));
    }
    if ([...this.#routes.values()].filter(route => route.status === 'active').length > 1) throw new Error('multiple active routes in snapshot');
    for (const experiment of state.experiments) {
      if (!experiment || typeof experiment.key !== 'string' || this.#experiments.has(experiment.key)) throw new Error('invalid experiment snapshot');
      this.#experiments.set(experiment.key, Object.freeze(structuredClone(experiment)));
    }
    this.#next = state.next;
  }
  open({ obligation, claim, discriminatingTest, expected }) {
    const route = Object.freeze({ id: `R${this.#next++}`, obligation: nonempty(obligation, 'obligation', 2000), claim: nonempty(claim, 'claim', 3000), discriminatingTest: nonempty(discriminatingTest, 'discriminatingTest', 3000), expected: nonempty(expected, 'expected', 3000), status: 'active', observations: [] });
    for (const [id, value] of this.#routes) if (value.status === 'active') this.#routes.set(id, Object.freeze({ ...value, status: 'superseded' }));
    this.#routes.set(route.id, route);
    return structuredClone(route);
  }
  active() { return structuredClone([...this.#routes.values()].find(route => route.status === 'active') ?? null); }
  admit(action, world, { asynchronous = false, maxRepeats = 1 } = {}) {
    const key = `${action}:${world}`;
    const prior = this.#experiments.get(key);
    if (!prior) return { allow: true, key, repeats: 0 };
    if (prior.repeats < maxRepeats) return { allow: true, key, repeats: prior.repeats, reason: 'bounded confirmation repeat' };
    if (asynchronous && prior.repeats < maxRepeats + 2) return { allow: true, key, repeats: prior.repeats, reason: 'bounded asynchronous observation' };
    if (prior.outcome === 'uncertain' && prior.repeats < maxRepeats + 1) return { allow: true, key, repeats: prior.repeats, reason: 'one uncertainty retry' };
    return { allow: false, key, repeats: prior.repeats + 1, reason: 'equivalent experiment already observed on the same artifact versions' };
  }
  record({ action, world, evidence, informative, outcome = 'observed' }) {
    const key = `${action}:${world}`;
    const prior = this.#experiments.get(key);
    this.#experiments.set(key, Object.freeze({ key, action, world, evidence, informative: Boolean(informative), outcome, repeats: (prior?.repeats ?? 0) + 1 }));
    const active = this.active();
    if (active) this.#routes.set(active.id, Object.freeze({ ...active, observations: [...active.observations, evidence].slice(-12) }));
  }
  close(status, evidence) {
    if (!['supported', 'refuted', 'inconclusive'].includes(status)) throw new Error('invalid route outcome');
    const active = this.active();
    if (!active) return null;
    const next = Object.freeze({ ...active, status, observations: [...new Set([...active.observations, evidence].filter(Boolean))] });
    this.#routes.set(active.id, next);
    return structuredClone(next);
  }
  experiments() { return [...this.#experiments.values()].map(value => structuredClone(value)); }
  routes() { return [...this.#routes.values()].map(value => structuredClone(value)); }
  snapshot() { return { next: this.#next, routes: this.routes(), experiments: this.experiments() }; }
}

export function inferArtifactKeys(tool, args = {}, frame = null) {
  const values = [];
  for (const key of ['path', 'file', 'target', 'destination']) if (typeof args[key] === 'string') values.push(args[key]);
  const command = args.command ?? args.cmd ?? args.script ?? '';
  for (const match of String(command).matchAll(/(?:^|\s)([\w./-]+\.[A-Za-z0-9_+-]+)(?=\s|$|[;,)])/g)) values.push(match[1]);
  for (const path of frame?.facts?.paths ?? []) values.push(path);
  return [...new Set(values)].sort().slice(0, 24);
}

export function memorySnapshot(goals, artifacts, hypotheses) {
  return {
    obligations: goals.list(),
    artifacts: artifacts.list(),
    route: hypotheses.active(),
    world: artifacts.worldKey(),
    identity: digest(stableJson([goals.list(), artifacts.list(), hypotheses.routes()])).slice(0, 20)
  };
}
