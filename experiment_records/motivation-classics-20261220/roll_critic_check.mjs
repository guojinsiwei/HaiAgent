// Offline only. Neither the fixture commands nor a reviewer's suggestions run here.
import {readFileSync} from 'node:fs';
import {pathToFileURL} from 'node:url';
import {RollDelta} from './roll_delta.mjs';
import {parseRoleOutput} from './frozen/roles.mjs';
import {normalizeCritic} from './frozen/public-contract.mjs';

const nonempty = s => typeof s === 'string' && !!s.trim();
const object = o => !!o && typeof o === 'object' && !Array.isArray(o);
const invalid = error => ({ok:false,error});

export function check({text,catalog} = {}) {
  if (!nonempty(text)) return invalid('empty reply');
  if (!Array.isArray(catalog) || catalog.some(q => !nonempty(q?.id) || !nonempty(q?.quote)) ||
      new Set(catalog.map(q=>q.id)).size !== catalog.length) return invalid('invalid catalog');
  let raw, plan;
  try { raw = parseRoleOutput(text); }
  catch { return invalid('invalid role JSON'); }
  try { plan = normalizeCritic(raw, catalog, 'plan_checks'); }
  catch { return invalid('invalid public requirement reference or plan structure'); }
  const {decision,checks = [],new_gaps:gaps = []} = plan;
  if (!['accept','revise'].includes(decision)) return invalid('invalid decision');
  if (!Array.isArray(checks) || checks.length > 2 ||
      checks.some(c => !object(c) || !nonempty(c.arguments?.command))) return invalid('invalid checks');
  if (!Array.isArray(gaps) || gaps.some(g => !object(g) || !nonempty(g.detail) ||
      !nonempty(g.requirement_quote) || !catalog.some(q => q.quote === g.requirement_quote)))
    return invalid('invalid new_gaps');
  // This stage has no prior gaps. An empty plan offers no action for the solver.
  if (!checks.length && (decision === 'accept' || !gaps.length)) return invalid('empty check plan');
  return {ok:true,decision,checks:checks.length,gaps:gaps.length};
}

// The same minimal accepted plan as test_roll_delta.mjs, without importing its test runner.
const initial = {task_model:{problem:'dtype loss',environment:'Python',unknowns:[]},
  new_routes:[{hypothesis:'cast in copy',mechanism:'trace a copied index',target:'index',
    steps:['inspect index','verify copy'],progress_signal:'preserved dtype',abandon_when:'type unchanged',
    evidence_ids:['E1'],evaluation:{suitability:0.8,disposition:'retain',reason:'observed',evidence_ids:['E1']}}],
  existing_evaluations:{},reason:'start with the index',evidence_ids:['E1']};

export async function fixture() {
  const scope = 'sha256:' + 'a'.repeat(64), changed = 'sha256:' + 'b'.repeat(64);
  const delta = new RollDelta('Preserve Unicode labels during a deep copy. Keep the original index dtype and its order.',scope);
  delta.patch = 'diff --git a/index.py b/index.py\n--- a/index.py\n+++ b/index.py\n@@ -1,2 +1,2 @@\n def copy_index(index):\n-    return index.astype(str)\n+    return index.copy()\n';
  const receipt = (command,output,scopeAfter=changed) => ({command,result:{output,returncode:0},scopeAfter});
  const prefix = [receipt('cat index.py','def copy_index(index):\n    return index.astype(str)\n',scope),
    receipt('python edit_copy.py','Updated index.py')];
  for (const kind of ['unicode','integer','float','string','numeric','sliced','empty','scalar',
                      'labels','nested','sorted','reversed','duplicate','mixed']) {
    const file = 'tests/test_copy_' + kind + '.py';
    const lines = Array.from({length:15}, (_,i) =>
      file + '::test_preserve_index_after_copy[case_' + i + '] PASSED [' + Math.floor(100*(i+1)/15) + '%]');
    prefix.push(receipt('python -m pytest -vv ' + file, [...lines,'================ 15 passed in 0.14s ================'].join('\n')));
  }
  await delta.resume(prefix,async () => JSON.stringify(initial));
  if (!delta.p.state.active) throw Error('fixture plan not accepted');
  let request;
  try {
    await delta.before('echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT && git add -A && git diff --cached',
      async ({role,system,payload}) => {
        if (role !== 'critic') throw Error('unexpected fixture role');
        request = {system,payload};
        throw request; // stop at the request boundary, before any reply or dispatch
      });
  } catch (e) {
    if (request && e === request) return request;
    throw e;
  }
  throw Error('fixture review not requested');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  let result;
  try {
    const input = JSON.parse(readFileSync(0,'utf8'));
    result = input?.fixture === true ? await fixture() : check(input);
  } catch { result = invalid('invalid input or fixture initialization'); }
  console.log(JSON.stringify(result));
}
