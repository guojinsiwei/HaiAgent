import {commandIdentity, digest} from './policy.mjs';
import {substantiveSilentCheck} from './subgoals.mjs';

// These two strings describe the selected route. A Monitor citation is an
// attributed interpretation; matching a word in a tool log is insufficient.
const fields = ['progress_signal', 'abandon_when'];
export const PLANNER_CHECK_BINDING = 'If a listed public subgoal check exactly expresses a route condition, you may write the whole condition as G1@1 passes or G1@1 fails using its actual ID and revision. Otherwise describe the condition normally.';

export function bindRouteChecks(route, goals) {
  const pins = {};
  for (const field of fields) {
    const m = route[field]?.trim().match(/^(G[1-9]\d{0,2})@([1-9]\d*) (passes|fails)[.!]?$/u);
    const goal = m && goals[m[1]];
    if (goal?.definition?.verification && goal.revision === Number(m[2]))
      pins[field] = {scope:digest([m[1],goal.revision,goal.definition]), passed:m[3]==='passes'};
  }
  if (Object.keys(pins).length) route.conditionChecks = pins;
}
const usable = row => row?.id && row.tool === 'bash' && row.complete === true && row.executed === true &&
  !row.nativeToolError && !row.timedOut && !row.aborted && !row.displayPartial &&
  (!row.jobStage || row.jobStage === 'final') && Number.isInteger(row.exitCode) &&
  row.shellStageCoverage !== 'unknown_composite_statuses' && !row.pipelineNonzero &&
  typeof row.after === 'string' && row.after.startsWith('sha256:');

export const MONITOR_ROUTE_BINDING = 'If a fresh measured result advances a specific part of the active progress_signal, or establishes a sufficient abandon_when condition, optionally return route_condition:{route_id,revision,field,support:[{id,channel,quote}]}. Cite exact measurement or diagnostic lines from current-route evidence. Check names, data, direction, thresholds and compound conditions. Omit for unknown scope, mere reads, repeated known facts, or a pending check.';

// The public verifier must be named before execution. Accept only a complete
// scoped pytest invocation, never a shell expression, collection or filter.
function declaredTest(text) {
  if (typeof text !== 'string') return null;
  const m = text.trim().match(/^(?:if\s+)?\x60?pytest\s+([A-Za-z0-9_./:-]+)\x60?\s+(passes|fails)[.!]?$/iu);
  return m && !m[1].startsWith('-') ? {scope:m[1], passed:m[2].toLowerCase() === 'passes'} : null;
}

function pytestResult(row, scope) {
  if (!usable(row) || row.arguments?.workdir && row.arguments.workdir !== '.') return null;
  const [kind, exe, args] = commandIdentity(row.command ?? '');
  if (kind !== 'literal' || exe !== 'pytest' || args.filter(a => a !== '-q').join(' ') !== scope) return null;
  const summary = row.stdout?.trim().split('\n').at(-1) ?? '';
  const match = summary.match(/^=*\s*(\d+ (?:passed|failed)(?:, \d+ (?:passed|failed))*) in \d+(?:\.\d+)?s\s*=*$/u);
  if (!match || !/\b[1-9]\d* (?:passed|failed)/u.test(match[1])) return null;
  const failed = /\b[1-9]\d* failed/u.test(match[1]);
  return row.exitCode === Number(failed) ? !failed : null;
}

export function substantive(row) {
  if (!usable(row)) return false;
  const [kind, exe, args] = commandIdentity(row.command ?? '');
  if (kind !== 'literal') return false;
  if (substantiveSilentCheck({command:row.command})) return true;
  // A real program invocation can report a measurement. Exclude text and
  // source inspection, inline snippets, and scripts of unknown identity.
  const runner = /^(?:python[\d.]*|node|ruby|perl)$/u.test(exe);
  const file = runner ? args[0] : exe.startsWith('./') ? exe : null;
  if (!file || !/^(?:\.\/)?[\w./-]+$/u.test(file) || file.startsWith('-')) return false;
  const script = file.replace(/^\.\//u,'');
  return row.observedTargets?.includes(script) && row.dependenciesBefore?.[script]?.startsWith('file:') &&
    row.dependenciesBefore[script] === row.dependenciesAfter?.[script];
}

function containsLine(text, line) {
  return typeof text === 'string' && text.split('\n').some(observed => observed.trim() === line);
}

const number = '[-+]?(?:\\d+(?:\\.\\d+)?|\\.\\d+)(?:e[-+]?\\d+)?';
const metricLine = new RegExp('^([a-z][a-z_ 0-9]{0,64}?)\\s*[:=]\\s*('+number+')(%)?$','iu');
const scalar = line => {
  const match = line.trim().match(metricLine);
  if (!match || !Number.isFinite(Number(match[2]))) return null;
  const label = match[1].toLowerCase().replaceAll('_',' ').replace(/\s+/gu,' ').trim();
  const name = label.replace(/^(?:baseline|original|previous|current|updated|candidate|saved model|new)\s+/u,'');
  const side = name === label ? 'value' : /^(?:baseline|original|previous) /u.test(label) ? 'prior' : 'candidate';
  return {name, side, value:Number(match[2]), unit:match[3] ?? ''};
};

function compare(a, op, b) {
  if (['<','below','under','less than'].includes(op)) return a < b;
  if (['<=','≤','at most','at or below','no more than'].includes(op)) return a <= b;
  if (['>','above','over','greater than'].includes(op)) return a > b;
  return a >= b;
}

// A pair must be measured by the same process on a named, fingerprinted
// input. Imported helpers and a verifier's own file do not identify its data.
function measuredSubject(row, route) {
  const [,exe,args] = commandIdentity(row.command);
  const operands = /^(?:python[\d.]*|perl|ruby|node)$/u.test(exe) ? args.slice(1) : args;
  const description = [route.target, route.progress_signal, route.abandon_when].join(' ');
  const namedFiles = new Set(description.match(/[\w/.-]+\.[a-z][a-z0-9]{0,9}\b/giu) ?? []);
  const subjects = operands.filter((raw,i)=>{
    const target = raw.replace(/^\.\//u,'');
    const explicit = /^(?:--dataset|--input|--data|--fixture)$/u.test(operands[i-1] ?? '');
    if (!explicit && !namedFiles.has(target)) return false;
    if (namedFiles.size && !namedFiles.has(target)) return false;
    return row.observedTargets?.includes(target) && /^(?:file|dir):/u.test(row.dependenciesBefore?.[target] ?? '') &&
      row.dependenciesBefore[target] === row.dependenciesAfter?.[target];
  });
  return subjects.length === 1 ? subjects[0] : null;
}

function verifyMetric(route, field, row, quotes) {
  const condition = route[field].trim().replace(/[.!]$/u,'');
  const named = quotes.map(scalar);
  const subject = measuredSubject(row,route);
  if (named.some(x=>!x) || !named.length || !subject) return null;
  const {name,unit} = named[0];
  if (!named.every(x=>x.name === name && x.unit === unit)) return null;
  const all = row.stdout.split('\n').map(scalar).filter(x=>x?.name === name);
  if (all.length !== named.length || !all.every(x=>named.some(y=>x.side===y.side && x.value===y.value && x.unit===y.unit))) return null;
  const term = name.replaceAll(' ','[ _-]+');
  const op = '(<=|>=|≤|≥|<|>|at least|at most|at or below|at or above|no more than|less than|greater than|below|above|under|over)';
  const pattern = '\\b'+term+'\\s*(?:(?:is|of|remains|stays)\\s+)?'+op+'\\s*('+number+')(%)?(?![\\w.%])';
  // One conjunct may show progress, but a failed conjunct only refutes a
  // route when the declared abandon condition is sufficient on its own.
  const expr = new RegExp(field === 'abandon_when' ? '^(?:if\\s+)?(?:the\\s+)?'+pattern+'[.!]?$' : pattern,'iu');
  const limit = condition.trim().match(expr);
  if (named.length === 1 && limit && !/\b(?:not|never|unless|cannot|fails to)\b/iu.test(condition.slice(0,limit.index)) &&
      (limit[3] ?? '') === unit && compare(named[0].value,limit[1].toLowerCase(),Number(limit[2])))
    return {metric:name,value:named[0].value,operator:limit[1],limit:Number(limit[2]),unit,subject};
  if (field !== 'progress_signal' || named.length !== 2 || /\b(?:not|unless|cannot|never)\b/iu.test(condition)) return null;
  const prior = named.find(x=>x.side==='prior'), candidate = named.find(x=>x.side==='candidate');
  if (!prior || !candidate) return null;
  // A threshold and a direction are independent requirements. A single
  // comparison cannot establish compound satisfaction.
  const relation = new RegExp('\\b(lower|smaller|reduced|decreased|higher|larger|increased)\\s+(?:(?:dataset|validation|test|measured)\\s+)?'+term+'\\b','iu').exec(condition);
  if (!relation) return null;
  const lower = /lower|smaller|reduced|decreased/iu.test(relation[1]);
  return (lower ? candidate.value < prior.value : candidate.value > prior.value)
    ? {metric:name,prior:prior.value,value:candidate.value,operator:lower?'<':'>',unit,subject} : null;
}

// The original validated Monitor verdict remains independent of this optional
// report. Only currently supplied, route-owned, complete receipts can back it.
export function monitorRouteCondition(route, revision, review, supplied, rows) {
  const report = review.route_condition;
  if (!report || !route || report.route_id !== route.id || report.revision !== revision ||
      !fields.includes(report.field) || !route[report.field] || route[report.field].length > 400 ||
      !Array.isArray(report.support) || !report.support.length || report.support.length > 3) return null;
  const progress = report.field === 'progress_signal';
  if (progress ? review.verdict !== 'progress' : review.verdict === 'progress') return null;
  const ids = [], quotes = [];
  for (const citation of report.support) {
    if (!citation || !['stdout','stderr'].includes(citation.channel) || typeof citation.quote !== 'string') return null;
    const {id, channel} = citation, line = citation.quote.trim();
    const index = rows.findIndex(row => row.id === id), row = rows[index];
    if (!line || line.length > 240 || !review.evidence_ids?.includes(id) || !substantive(row) ||
        !containsLine(row[channel],line) || !containsLine(supplied[id]?.[channel],line)) return null;
    if (row.exitCode !== 0 || row.clean !== true || channel !== 'stdout') return null;
    // A repeated, identical result from the same check is not a new fact.
    if (rows.slice(0,index).some(r => usable(r) && r.key === row.key && containsLine(r[channel],line))) return null;
    ids.push(id); quotes.push(line);
  }
  if (new Set(ids).size !== 1 || new Set(quotes).size !== quotes.length) return null;
  const row = rows.find(r=>r.id===ids[0]);
  const measurement = verifyMetric(route,report.field,row,quotes);
  return measurement ? {field:report.field, conditionId:digest(route[report.field]), evidenceIds:[row.id],
    source:'monitor_cited_measurement', measurement} : null;
}

export function routeConditionSignal(route, rows, isInspection, assessment) {
  if (!route || rows.length === 0) return null;
  function fresh(signal) {
    const index = Math.max(...signal.evidenceIds.map(id => rows.findIndex(row => row.id === id)));
    if (index < 0 || signal.evidenceIds.some(id => !rows.some(row => row.id === id))) return null;
    const suffix = rows.slice(index + 1);
    return suffix.every(row => isInspection(row,rows[index].after)) ? {...signal, stepsAfter:suffix.length} : null;
  }
  for (const field of ['abandon_when','progress_signal']) {
    if (assessment?.field === field && assessment.conditionId === digest(route[field])) {
      const current = fresh(assessment);
      if (current) return current;
    }
    const test = declaredTest(route[field]);
    const pin = route.conditionChecks?.[field];
    if (!test && !pin) continue;
    const expected = test ?? pin;
    const checks = rows.map(row => ({row,passed:test ? pytestResult(row,test.scope) :
      substantive(row) ? row.reviewChecks?.find(check=>check.scope === pin.scope)?.passed : null}))
      .filter(r => typeof r.passed === 'boolean');
    const last = checks.at(-1);
    if (!last || last.passed !== expected.passed || checks.at(-2)?.passed === last.passed) continue;
    const hit = fresh({field, conditionId:digest(route[field]), evidenceIds:[last.row.id],
      source:test ? 'declared_public_test' : 'registered_public_goal'});
    if (hit) return hit;
  }
  return null;
}
