const parents=['HLD_v7_iteration','HLD_v7_paired_repair','HLD_v7_paired_round'].map(
  name=>new URL('../../'+name+'/verification/',import.meta.url).href);
parents.push(new URL('../../HLD_cli/tests/',import.meta.url).href);
const candidate=new URL('../src/',import.meta.url);

export function resolve(specifier,context,nextResolve) {
  if(specifier.startsWith('../src/') && parents.some(url=>context.parentURL?.startsWith(url))) {
    return nextResolve(new URL(specifier.slice(7),candidate).href,context);
  }
  return nextResolve(specifier,context);
}
