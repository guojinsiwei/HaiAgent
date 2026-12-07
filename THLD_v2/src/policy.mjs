import { digest, exactObject, integer, nonempty, stable, deepFreeze } from './util.mjs';

const REQUIRED_PATHS = ['begin', 'advance', 'diagnose', 'replan', 'finish'];
const ROLES = new Set(['planner', 'solver', 'monitor', 'critic']);

export const DEFAULT_POLICY = Object.freeze({
  schema: 1,
  name: 'thld-default',
  roles: Object.freeze({
    begin: Object.freeze(['planner', 'solver']),
    advance: Object.freeze(['solver']),
    diagnose: Object.freeze(['monitor', 'solver']),
    replan: Object.freeze(['monitor', 'planner', 'solver']),
    finish: Object.freeze(['critic'])
  }),
  signals: Object.freeze({ sameExperiment: 2, noInformation: 3, noObligationProgress: 5, maxRecentFrames: 8, maxEvidenceRefs: 12 }),
  strategies: Object.freeze({
    planner: 'Choose a falsifiable route that advances one pending obligation.',
    monitor: 'Classify the latest real observation and identify the smallest unresolved blocker.',
    solver: 'Prefer an implementation change or a discriminating experiment; cite changed inputs for reruns.',
    critic: 'Check every original obligation against current public evidence independently.'
  })
});

export class Workflow {
  constructor(spec = DEFAULT_POLICY) {
    exactObject(spec, ['schema', 'name', 'roles', 'signals', 'strategies'], 'workflow');
    if (spec.schema !== 1) throw new Error('unsupported workflow schema');
    nonempty(spec.name, 'workflow name', 80);
    exactObject(spec.roles, REQUIRED_PATHS, 'workflow roles');
    for (const path of REQUIRED_PATHS) {
      const sequence = spec.roles[path];
      if (!Array.isArray(sequence) || !sequence.length || sequence.length > 4 || sequence.some(role => !ROLES.has(role))) throw new Error(`invalid ${path} role path`);
    }
    if (spec.roles.begin.at(-1) !== 'solver' || spec.roles.advance.at(-1) !== 'solver' || spec.roles.replan.at(-1) !== 'solver') throw new Error('executable paths must end with solver');
    if (spec.roles.finish.length !== 1 || spec.roles.finish[0] !== 'critic') throw new Error('finish is an independent critic path');
    exactObject(spec.signals, ['sameExperiment', 'noInformation', 'noObligationProgress', 'maxRecentFrames', 'maxEvidenceRefs'], 'workflow signals');
    for (const [key, value] of Object.entries(spec.signals)) integer(value, { min: 1, max: key.startsWith('max') ? 64 : 12, label: key });
    exactObject(spec.strategies, ['planner', 'monitor', 'solver', 'critic'], 'workflow strategies');
    for (const [key, value] of Object.entries(spec.strategies)) nonempty(value, `${key} strategy`, 1000);
    this.spec = deepFreeze(structuredClone(spec));
    this.identity = digest(stable(this.spec));
    Object.freeze(this);
  }
  toJSON() { return structuredClone(this.spec); }
  path(trigger) { return [...this.spec.roles[trigger]]; }
  get signals() { return { ...this.spec.signals }; }
  strategy(role) { return this.spec.strategies[role]; }
}
