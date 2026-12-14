// Historical suites import a solver using ../src. Rebind only those imports,
// leaving each historical comparison arm and its local fixtures intact.
const suites = ['HLD_v7_iteration', 'HLD_v7_paired_repair', 'HLD_v7_evidence_delta']
  .map(name => new URL('../../' + name + '/verification/', import.meta.url).href);
const source = process.env.DELTA2_REGRESSION_ARM === 'frozen'
  ? new URL('../../HLD_v7_evidence_delta/frozen/DELTA-20261208-5e342ae55aae/source/', import.meta.url)
  : new URL('../src/', import.meta.url);

export function resolve(specifier, context, nextResolve) {
  if (specifier.startsWith('../src/') && suites.some(url => context.parentURL?.startsWith(url))) {
    return nextResolve(new URL(specifier.slice('../src/'.length), source).href, context);
  }
  return nextResolve(specifier, context);
}
