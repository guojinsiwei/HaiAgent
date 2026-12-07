// Redirect the two inherited behavioral suites to the candidate. Each suite
// continues to read its original fixtures and verify its own source lock.
const suites = ['HLD_v7_iteration','HLD_v7_paired_repair'].map(name =>
  new URL('../../'+name+'/verification/',import.meta.url).href);
const candidate = new URL('../src/',import.meta.url);

export function resolve(specifier,context,nextResolve) {
  if (specifier.startsWith('../src/') && suites.some(url=>context.parentURL?.startsWith(url))) {
    return nextResolve(new URL(specifier.slice('../src/'.length),candidate).href,context);
  }
  return nextResolve(specifier,context);
}
