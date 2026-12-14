// An ordinary review can ask how to obtain a missing measurement. Repeated
// pages alone do not establish that the route or the task has failed.
const executionCriterion = /\b(?:measur(?:e[ds]?|ement|ements|ing)|benchmarks?|pytest|test suite|runtime ratio|numerical accuracy|public (?:test|check|comparison)|simulat(?:or|ion) (?:shows|produces|demonstrates)|successfully (?:runs?|builds?|compiles?))\b/iu;
const inspectionTools = new Set(['read','glob','grep']);

function returnedPage(row) {
  return row?.id && row.key && row.executed === true && row.complete === true &&
    inspectionTools.has(row.tool) && row.executionStatus === 'native_tool_returned' &&
    !row.displayPartial && !row.jobStage && !row.nativeToolError && !row.stderr &&
    typeof row.stdout === 'string' && row.stdout.length > 0 &&
    typeof row.before === 'string' && row.before.startsWith('sha256:') && row.before === row.after;
}

export function inspectionCycle(route, rows, threshold) {
  return executionCriterion.test(route?.progress_signal ?? '') ? repeatedPages(rows,threshold) : null;
}

export function repeatedPages(rows, threshold, wholeInterval = false) {
  if (rows.length < threshold + 2) return null;
  const scope = rows.at(-1)?.after;
  let start = rows.length;
  while (start > 0 && returnedPage(rows[start-1]) && rows[start-1].after === scope) start--;
  if ((wholeInterval && start !== 0) || rows.length - start < threshold + 2) return null;

  // Use the native action identity (which includes the requested page) and
  // exact returned content. A new page, a new key or changed content resets
  // the redundant suffix even when the surrounding workspace is unchanged.
  const latest = new Map(), repeated = new Map();
  let redundant = 0;
  for (let i = start; i < rows.length; i++) {
    const row = rows[i], previous = latest.get(row.key);
    if (previous && previous.id !== row.id && previous.tool === row.tool && previous.stdout === row.stdout) {
      redundant++;
      if (!repeated.has(row.key)) repeated.set(row.key, previous.id);
    } else {
      redundant = 0;
      repeated.clear();
    }
    latest.set(row.key,row);
  }
  if (redundant < threshold || repeated.size < 2) return null;
  return {evidenceIds:[...new Set([...repeated.values(),...rows.slice(-threshold).map(row=>row.id)])],
    redundant, distinctRepeatedActions:repeated.size};
}
