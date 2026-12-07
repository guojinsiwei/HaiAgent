import { createHash } from 'node:crypto';

const hash = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');

// Compare two experiments, including their inputs. One narrow equivalence is
// a numbered scratch directory which a script explicitly removes and creates
// before use. Other paths, numeric parameters and the program body stay exact.
function action(args) {
  if (!args || typeof args.command !== 'string' || !args.command.trim()) return null;
  const command = args.command;
  const options = Object.entries(args).filter(([k]) => k !== 'description' && k !== 'command')
    .sort(([a], [b]) => a.localeCompare(b));
  const fresh = command.match(/(?:^|\n)[ \t]*shutil\.rmtree\((['"])(\/tmp\/[A-Za-z_][\w-]*?\d+)\1,\s*ignore_errors=True\);\s*os\.makedirs\(\1\2\1\)/u);
  let family = command;
  if (fresh) {
    const scratch = fresh[2];
    // Normalize only literal paths at a component boundary. Do not rewrite
    // inputs sharing a similar name, nor uses before the fresh declaration.
    if (!command.slice(0, fresh.index).includes(scratch)) {
      family = command.replace(/(["'])(\/tmp\/[\w-]+)(?=\/|\1)/gu,
        (literal, quote, dir) => dir === scratch ? quote + dir.replace(/\d+$/u, '{scratch}') : literal);
    }
  }
  return {exact: hash([command, options]), family: hash([family, options])};
}

function clear(state) {
  delete state.run;
  delete state.pendingNotice;
}

function eligible(row, passed) {
  return !passed && row.tool === 'bash' && row.executed === true && row.complete === true &&
    !row.jobStage && !row.nativeToolError && row.checkStatus !== 'public_check_passed' &&
    row.before?.startsWith('sha256:') && row.before === row.after && Number.isInteger(row.exitCode) &&
    !!(row.stdout?.trim() || row.stderr?.trim()) &&
    !row.observedTargets?.includes('@external-state') &&
    !/\b(?:curl|wget|fetch|requests|urllib|socket|random|sleep|clock_gettime|time\.time)\b/u.test(row.command ?? '');
}

export function observeOutcome(state, row, {passed = false} = {}) {
  const id = eligible(row, passed) && action(row.arguments ?? {command: row.command});
  if (!id) { clear(state); return null; }
  const output = hash([row.exitCode, row.rawHashes?.stdout ?? row.stdout, row.rawHashes?.stderr ?? row.stderr]);
  let run = state.run;
  if (!run || run.scope !== row.before || run.family !== id.family || run.output !== output) {
    clear(state);
    run = state.run = {scope: row.before, family: id.family, output, first: id.exact,
      sawVariant: false, count: 0, evidence_ids: [], deferred: false};
  }
  run.count++;
  run.sawVariant ||= run.first !== id.exact;
  if (run.count <= 3) run.evidence_ids.push(row.id);
  if (run.count !== 3) return null;
  const text = 'The last three completed probes (' + run.evidence_ids.join(', ') +
    ') ran the same operation and returned identical output in the observed workspace. ' +
    'Use those receipts. Compare the observed result to the original task. ' +
    'If the required result is already present, verify the saved deliverable directly. ' +
    'Otherwise execute a check that distinguishes two explanations, or change an implementation/input that could alter the result. ' +
    'Changing only the scratch directory repeats this experiment.';
  const notice = {text, evidence_ids: [...run.evidence_ids]};
  state.pendingNotice = notice;
  return notice;
}

export function beforeOutcome(state, call, scope) {
  const run = state.run;
  if (!run || run.count < 3 || run.deferred || call.name !== 'bash' || scope !== run.scope) return null;
  const id = action(call.arguments);
  if (!id || id.family !== run.family || (!run.sawVariant && id.exact !== run.first)) return null;
  run.deferred = true;
  return {allowed: false, executed: false, reason: 'unchanged_result_retry', evidence_ids: [...run.evidence_ids],
    instruction: 'This repeat was deferred once. Read the cited observations and execute a different check or repair. ' +
      'If repetition is required by the task or the external input changed, a fresh execution is permitted.'};
}
