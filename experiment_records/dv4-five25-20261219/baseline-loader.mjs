// Use the new solver for both layers of inherited tests. Keep historical
// controls, fixture files, transport and their independent pin checks intact.
const suites = ['HLD_v7_iteration', 'HLD_v7_paired_repair'].map(name =>
  new URL('../../' + name + '/verification/', import.meta.url).href);
const src = new URL('../../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source/', import.meta.url);

export function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith('../src/') && suites.some(url => context.parentURL?.startsWith(url))) {
    return nextResolve(new URL(specifier.slice('../src/'.length), src).href, context);
  }
  return nextResolve(specifier, context);
}

