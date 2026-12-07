// Resolve the frozen V7 tests against this candidate. DSH itself still loads
// from the workspace installation used for the original host regression.
const tests = new URL('../../HLD_cli/.runtime/historical-baseline/tests/', import.meta.url);
const candidate = new URL('../src/', import.meta.url);

export function resolve(specifier, context, nextResolve) {
  if (context.parentURL?.startsWith(tests.href) && specifier.startsWith('../src/')) {
    return nextResolve(new URL(specifier.slice('../src/'.length), candidate).href, context);
  }
  return nextResolve(specifier, context);
}
