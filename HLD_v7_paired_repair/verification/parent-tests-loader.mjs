// Run the pinned parent's regression suite against this plugin. Keep its test
// fixtures, frozen V7 control, transport and independent source-lock check intact.
const parentTests = new URL('../../HLD_v7_iteration/verification/', import.meta.url).href;
const candidate = new URL('../src/', import.meta.url);

export function resolve(specifier, context, nextResolve) {
  if (context.parentURL?.startsWith(parentTests) && specifier.startsWith('../src/')) {
    return nextResolve(new URL(specifier.slice('../src/'.length), candidate).href, context);
  }
  return nextResolve(specifier, context);
}
