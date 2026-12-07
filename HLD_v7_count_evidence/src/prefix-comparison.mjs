import {posix} from 'node:path';
import {digest} from './policy.mjs';

const comparisonGuidance =
  'Decode both complete outputs. Verify the required shape, exact sample counts and legal value ranges before pairing samples; never silently truncate to the shorter input. ' +
  'If generated data is malformed, fix the producer and regenerate the output before scoring. Use the publicly defined metric; if the formula is unspecified, label any estimate a proxy. ' +
  'If a valid full-output measurement already misses the target, edit the producer now, regenerate the output, and repeat that measurement.';

function prefixRead(command) {
  // Only literal, read-only prefixes. Offset/page changes may be productive.
  const match = /^(?:sed -n '1,([1-9]\d{0,7})p'|head (?:-n |-)([1-9]\d{0,7})) ([\w./-]+)(?: \| cut -c1-([1-9]\d{0,7}))?$/u.exec(command);
  if (!match || match[3].startsWith('-')) return null;
  return {lines:Number(match[1] ?? match[2]), file:match[3], width:match[4] ?? null};
}

function trackedFile(versions, root, cwd, file) {
  const name = posix.relative(root, posix.resolve(cwd, file));
  if (!name || name === '..' || name.startsWith('../')) return null;
  const version = versions?.[name];
  if (!/^file:[0-9a-f]{64}$/u.test(version ?? '')) return null;
  return [name, version];
}

function comparison(task, call, versions) {
  if (call.name !== 'bash' || call.arguments?.run_in_background || /^kz-(?:critic|rollback)-/u.test(call.callId ?? '')) return;
  const root = task.config?.workspace, command = call.arguments?.command;
  if (!root || typeof command !== 'string') return;
  const parts = command.trim().match(/^(?:cd (\/[\w./-]+) && )?([^;\n]+);\s*echo ([-=]{2,8});\s*([^;\n]+)$/u);
  if (!parts) return;
  const [, directory, first, separator, second] = parts;
  const left = prefixRead(first), right = prefixRead(second);
  if (!left || !right || left.lines !== right.lines || left.width !== right.width) return;
  if ([call.arguments.workdir ?? '.', directory ?? '.', left.file, right.file].some(path => path.split('/').includes('..'))) return;
  const cwd = posix.resolve(root, call.arguments.workdir ?? '.', directory ?? '.');
  const files = [left, right].map(read => trackedFile(versions, root, cwd, read.file));
  if (files.includes(null) || files[0][0] === files[1][0]) return;
  return {files, separator, lines:left.lines, family:digest([files, left.width, separator])};
}

export function observePrefixComparison(task, call, row) {
  if (row.exitCode !== 0 || row.stderr || row.goalProofs?.length || row.checkStatus === 'public_check_passed') return;
  const sample = comparison(task, call, row.dependenciesAfter);
  if (!sample || sample.files.some(([name,version])=>row.dependenciesBefore?.[name] !== version)) return;
  const {files, separator, family, lines} = sample;
  const pages = row.stdout?.split('\n' + separator + '\n');
  if (pages?.length !== 2) return;
  const [a, b] = pages.map(page => page.trimEnd().split('\n'));
  const line = a.findIndex((value, i) => i < b.length && value !== b[i]);
  if (line < 0) return;
  const obligation = row.goalContext ?? null;
  const key = digest([family, obligation, line, a[line], b[line]]);
  const state = task.state, previous = state.prefixComparison;
  const continues = previous?.key === key && previous.step + 1 === state.observed && lines > previous.lines;
  const ids = [...(continues ? previous.ids : []), row.id].slice(-3);
  const count = continues ? previous.count + 1 : 1;
  state.prefixComparison = {key, family, obligation, lines, step:state.observed, ids, count,
    line:line+1, sample:[a[line].slice(0,80), b[line].slice(0,80)],
    allowThrough:continues ? previous.allowThrough : 0};
  if (count !== 3) return;

  const reason = 'Three expanding prefix comparisons of ' + files.map(([name]) => name).join(' and ') +
    ' retain the same difference at displayed line ' + (line + 1) + ' (' + ids.join(', ') + ').';
  const next_check = comparisonGuidance;
  task.notice(reason + ' ' + next_check);
  task.planner.queue('repeated_observation_loop', ids);
  if (task.planner.state.pending?.kind === 'repeated_observation_loop')
    task.planner.attachHandoff({reason, next_check, evidence_ids:ids}, [row], row.goalContext ?? null);
}

export function prefixComparisonFollowup(task, call, proposal) {
  const previous = task.state.prefixComparison;
  if (!previous || previous.count < 3 || previous.count < previous.allowThrough ||
      previous.step !== task.state.observed || previous.obligation !== task.routeObligation()) return null;
  // The host refreshed these file fingerprints at permission time, even when
  // the global tree exceeded its observation bound. No result is cached.
  const sample = comparison(task, call, task.state.dependencies);
  if (!sample || sample.family !== previous.family || sample.lines <= previous.lines ||
      sample.lines >= 2 * previous.lines) return null;
  const justified = proposal?.strategy_adjustment?.trim() && proposal.evidence_ids?.some(id=>previous.ids.includes(id));
  if (justified || previous.offered === sample.lines || previous.declined >= 2) {
    // A resubmission confirms intent. Two ignored offers also fail open to
    // prevent a series of denied tools from exhausting the task budget.
    previous.allowThrough = previous.count + 3;
    return null;
  }
  previous.offered = sample.lines;
  previous.declined = (previous.declined ?? 0) + 1;
  return {allowed:false, executed:false, reason:'expanding_prefix_comparison',
    receipts:previous.ids, displayed_line:previous.line, observed_excerpts:previous.sample,
    instruction:comparisonGuidance + ' A targeted range, independent metric, or direct edit can run now. Repeat this request for an intentional wider sample.'};
}
