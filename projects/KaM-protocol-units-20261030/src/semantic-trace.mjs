// Task-local, attributed visual descriptions. This module never judges progress,
// selects actions, or writes TaskMemory. Original screenshots remain authoritative.
const SOURCE = { source: 'converter', attribution: 'visual_interpretation' };
const STATE_KEYS = ['version', 'taskId', 'current', 'records', 'segments', 'lastEvidenceNumber', 'nextSegmentId'];
const CURRENT_KEYS = ['frame_id', 'app', 'surface', 'visible_facts', 'unknowns'];
const RECORD_KEYS = ['evidence_id', 'before_frame_id', 'after_frame_id', 'operation', 'observed_changes', 'unchanged', 'unknowns'];
const SEGMENT_KEYS = ['summary', 'evidence_ids'];
const TAG_KEYS = Object.keys(SOURCE);
const clone = structuredClone;
const check = (ok, message) => { if (!ok) throw new Error(`semantic trace: ${message}`); };
const QUERY_STOP_WORDS = new Set(('a an and are as at be been by can current document for from has have in is it ' +
  'its of on or page screen screenshot surface that the their then there this to unknown unverified visible was were ' +
  'will window with 当前 页面 窗口 可见 未知').split(' '));

// A bounded, deterministic lexical index. No embeddings, extra model requests,
// inferred synonyms, or promotion of stored interpretations to current facts.
function terms(value) {
  const tokens = new Set();
  for (const word of value.normalize('NFKC').toLowerCase().match(/\p{Script=Han}+|[\p{L}\p{N}]+/gu) ?? []) {
    if (QUERY_STOP_WORDS.has(word) || /^\p{N}+$/u.test(word)) continue;
    if (/^\p{Script=Han}+$/u.test(word)) {
      if (word.length > 1) tokens.add(word);
      for (let i = 0; i < word.length - 1; i++) {
        const pair = word.slice(i, i + 2);
        if (!QUERY_STOP_WORDS.has(pair)) tokens.add(pair);
      }
    } else if (word.length > 1) tokens.add(word);
  }
  return tokens;
}

function object(value, label) {
  check(value !== null && typeof value === 'object' && !Array.isArray(value) &&
    [Object.prototype, null].includes(Object.getPrototypeOf(value)), `${label} must be an object`);
}
function exact(value, keys, label) {
  object(value, label);
  const supplied = Reflect.ownKeys(value);
  check(supplied.length === keys.length && supplied.every(key => keys.includes(key)) &&
    keys.every(key => Object.hasOwn(value, key)), `${label} has missing or unknown fields`);
}
function string(value, max, label) {
  check(typeof value === 'string' && value.trim().length > 0 && value.length <= max,
    `${label} must be nonempty text of at most ${max} characters`);
}
function array(value, max, label) {
  check(Array.isArray(value) && value.length <= max, `${label} must be an array of at most ${max} items`);
  for (let i = 0; i < value.length; i++) check(Object.hasOwn(value, i), `${label} must not contain holes`);
}
function notes(value, label) {
  array(value, 8, label);
  value.forEach((item, i) => string(item, 400, `${label}[${i}]`));
}
function numberId(value, prefix) {
  check(typeof value === 'string' && value.length <= 17 &&
    new RegExp(`^${prefix}${prefix === 'F' ? '(0|[1-9][0-9]*)' : '([1-9][0-9]*)'}$`).test(value),
  `invalid ${prefix} ID`);
  const n = Number(value.slice(1));
  check(Number.isSafeInteger(n), `unsafe ${prefix} ID`);
  return n;
}
function tags(value, label) {
  check(value.source === SOURCE.source && value.attribution === SOURCE.attribution,
    `${label} has invalid attribution`);
}
function current(value, tagged = false) {
  exact(value, [...CURRENT_KEYS, ...(tagged ? TAG_KEYS : [])], 'current_state');
  numberId(value.frame_id, 'F');
  string(value.app, 160, 'current_state.app');
  string(value.surface, 512, 'current_state.surface');
  notes(value.visible_facts, 'current_state.visible_facts');
  notes(value.unknowns, 'current_state.unknowns');
  if (tagged) tags(value, 'current_state');
}
function record(value, tagged = false) {
  exact(value, [...RECORD_KEYS, ...(tagged ? TAG_KEYS : [])], 'transition');
  numberId(value.evidence_id, 'E');
  check(numberId(value.before_frame_id, 'F') < numberId(value.after_frame_id, 'F'),
    'transition frame order is invalid');
  string(value.operation, 640, 'transition.operation');
  for (const key of ['observed_changes', 'unchanged', 'unknowns']) notes(value[key], `transition.${key}`);
  if (tagged) tags(value, 'transition');
}
function segment(value, tagged = false) {
  exact(value, [...SEGMENT_KEYS, ...(tagged ? ['id', ...TAG_KEYS] : [])], 'segment');
  string(value.summary, 1000, 'segment.summary');
  array(value.evidence_ids, 4, 'segment.evidence_ids');
  check(value.evidence_ids.length > 0, 'segment requires evidence');
  let last = 0;
  for (const id of value.evidence_ids) {
    const n = numberId(id, 'E');
    check(n > last, 'segment evidence must be unique and chronological');
    last = n;
  }
  if (tagged) { numberId(value.id, 'S'); tags(value, 'segment'); }
}

function checkpoint(state, taskId) {
  exact(state, STATE_KEYS, 'checkpoint');
  check(state.version === 1 && state.taskId === taskId, 'cross-task or unsupported checkpoint');
  check(Number.isSafeInteger(state.lastEvidenceNumber) && state.lastEvidenceNumber >= 0,
    'invalid evidence watermark');
  check(Number.isSafeInteger(state.nextSegmentId) && state.nextSegmentId >= 1,
    'invalid next segment ID');
  array(state.records, 96, 'checkpoint.records');
  array(state.segments, 32, 'checkpoint.segments');
  check(state.segments.length === Math.min(32, state.nextSegmentId - 1),
    'checkpoint segment retention is inconsistent');
  if (state.current !== null) current(state.current, true);
  if (!state.records.length) {
    check(state.lastEvidenceNumber === 0 && state.segments.length === 0 && state.nextSegmentId === 1,
      'empty history has inconsistent counters');
    return;
  }
  check(state.current !== null && state.segments.length > 0, 'history requires current state and segments');
  let lastE = 0;
  let lastFrame = 0;
  const recordIds = new Set();
  for (const row of state.records) {
    record(row, true);
    const n = numberId(row.evidence_id, 'E');
    check(n > lastE && numberId(row.before_frame_id, 'F') >= lastFrame,
      'checkpoint records must be chronological');
    check(numberId(row.after_frame_id, 'F') <= numberId(state.current.frame_id, 'F'),
      'checkpoint record is newer than current state');
    lastE = n; lastFrame = numberId(row.after_frame_id, 'F'); recordIds.add(row.evidence_id);
  }
  check(lastE === state.lastEvidenceNumber, 'checkpoint watermark does not match retained records');
  let lastS = 0;
  let segmentLastE = 0;
  const covered = new Set();
  for (const row of state.segments) {
    segment(row, true);
    const s = numberId(row.id, 'S');
    check(lastS === 0 || s === lastS + 1, 'checkpoint segment IDs must be consecutive');
    lastS = s;
    for (const id of row.evidence_ids) {
      const n = numberId(id, 'E');
      check(n > segmentLastE && n <= lastE, 'checkpoint segment evidence is invalid');
      if (n >= numberId(state.records[0].evidence_id, 'E'))
        check(recordIds.has(id), 'checkpoint segment references missing retained evidence');
      segmentLastE = n; covered.add(id);
    }
  }
  check(lastS + 1 === state.nextSegmentId && segmentLastE === lastE,
    'checkpoint segment counters or coverage are inconsistent');
  const firstCovered = numberId(state.segments[0].evidence_ids[0], 'E');
  for (const row of state.records) if (state.segments[0].id === 'S1' || numberId(row.evidence_id, 'E') >= firstCovered)
    check(covered.has(row.evidence_id), 'checkpoint segment coverage is incomplete');
}

export class SemanticTrace {
  #state;

  constructor({ taskId, state = null }) {
    string(taskId, 256, 'taskId');
    if (state !== null) checkpoint(state, taskId);
    this.#state = state === null ? { version: 1, taskId, current: null, records: [], segments: [],
      lastEvidenceNumber: 0, nextSegmentId: 1 } : clone(state);
  }

  // Expose a detached checkpoint; callers cannot mutate validated internal state.
  get state() { return clone(this.#state); }

  pending(allTransitions) {
    check(Array.isArray(allTransitions), 'transitions must be an array');
    const seen = new Set();
    const pending = [];
    for (const row of allTransitions) {
      object(row, 'transition archive row');
      const n = numberId(row.id, 'E');
      check(!seen.has(row.id), 'duplicate archived evidence ID');
      seen.add(row.id);
      if (n > this.#state.lastEvidenceNumber) pending.push(row);
    }
    return clone(pending.sort((a, b) => numberId(a.id, 'E') - numberId(b.id, 'E')));
  }

  apply(answer, { currentFrameId, frame_ids, evidence }) {
    const currentN = numberId(currentFrameId, 'F');
    array(frame_ids, 16, 'supplied frame_ids');
    frame_ids.forEach(id => numberId(id, 'F'));
    check(new Set(frame_ids).size === frame_ids.length && frame_ids.includes(currentFrameId),
      'current frame must be supplied exactly once');
    check(frame_ids.every(id => numberId(id, 'F') <= currentN), 'supplied frame is from the future');
    check(this.#state.current === null || currentN >= numberId(this.#state.current.frame_id, 'F'),
      'current frame cannot move backwards');
    object(evidence, 'supplied evidence');
    const evidenceIds = Reflect.ownKeys(evidence);
    check(evidenceIds.length <= 4, 'conversion batch exceeds four transitions');
    for (const id of evidenceIds) {
      check(numberId(id, 'E') > this.#state.lastEvidenceNumber, 'evidence already converted');
      const row = evidence[id];
      object(row, 'supplied evidence row');
      check(row.id === undefined || row.id === id, 'supplied evidence identity mismatch');
      check(row.taskId === undefined || row.taskId === this.#state.taskId, 'cross-task evidence rejected');
      check(row.task_id === undefined || row.task_id === this.#state.taskId, 'cross-task evidence rejected');
      array(row.frame_ids, 2, 'evidence.frame_ids');
      check(row.frame_ids.length === 2 && row.frame_ids.every(f => frame_ids.includes(f)),
        'evidence requires both supplied screenshots');
      check(numberId(row.frame_ids[0], 'F') < numberId(row.frame_ids[1], 'F'),
        'supplied evidence frame order is invalid');
    }
    evidenceIds.sort((a, b) => numberId(a, 'E') - numberId(b, 'E'));
    exact(answer, ['current_state', 'transitions', 'segments'], 'answer');
    current(answer.current_state);
    check(answer.current_state.frame_id === currentFrameId, 'current_state must reference the current frame');
    array(answer.transitions, 4, 'transitions');
    array(answer.segments, 4, 'segments');
    check(answer.transitions.length === evidenceIds.length, 'transitions must cover all supplied evidence');
    let lastFrame = this.#state.records.length ? numberId(this.#state.records.at(-1).after_frame_id, 'F') : 0;
    answer.transitions.forEach((row, i) => {
      record(row);
      check(row.evidence_id === evidenceIds[i], 'transitions must cover each evidence ID once in chronological order');
      const original = evidence[row.evidence_id];
      check(row.before_frame_id === original.frame_ids[0] && row.after_frame_id === original.frame_ids[1],
        'transition must preserve its actual before/after frame pair');
      check(numberId(row.before_frame_id, 'F') >= lastFrame, 'transition history moves backwards');
      lastFrame = numberId(row.after_frame_id, 'F');
    });
    const grouped = [];
    for (const row of answer.segments) { segment(row); grouped.push(...row.evidence_ids); }
    check(grouped.length === evidenceIds.length && grouped.every((id, i) => id === evidenceIds[i]),
      'segments must partition this batch exactly once in chronological order');
    check(Number.isSafeInteger(this.#state.nextSegmentId + answer.segments.length), 'segment ID overflow');

    // Build and validate the complete replacement before changing any live state.
    const next = clone(this.#state);
    next.current = { ...clone(answer.current_state), ...SOURCE };
    next.records.push(...answer.transitions.map(row => ({ ...clone(row), ...SOURCE })));
    next.records = next.records.slice(-96);
    next.segments.push(...answer.segments.map(row => ({ ...clone(row),
      id: `S${next.nextSegmentId++}`, ...SOURCE })));
    next.segments = next.segments.slice(-32);
    if (evidenceIds.length) next.lastEvidenceNumber = numberId(evidenceIds.at(-1), 'E');
    checkpoint(next, this.#state.taskId);
    this.#state = next;
    return this.view(currentFrameId);
  }

  recall(query, limit = 2) {
    check(typeof query === 'string' && query.length <= 8192, 'recall query must be text of at most 8192 characters');
    check(Number.isSafeInteger(limit) && limit >= 0, 'recall limit must be a nonnegative integer');
    const empty = { segments: [], records: [], evidence_ids: [] };
    const queryTerms = [...terms(query)].slice(0, 128);
    if (!queryTerms.length || limit === 0) return empty;
    const byId = new Map(this.#state.records.map(row => [row.evidence_id, row]));
    const candidates = this.#state.segments.slice(0, -6)
      // Never return a summary whose supporting retained records are incomplete.
      .filter(row => row.evidence_ids.every(id => byId.has(id)))
      .map(row => ({ row, tokens: terms([row.summary, ...row.evidence_ids.flatMap(id => {
        const record = byId.get(id);
        return [record.operation, ...record.observed_changes, ...record.unchanged, ...record.unknowns];
      })].join(' ')) }));
    const frequencies = new Map(queryTerms.map(term => [term,
      candidates.reduce((count, candidate) => count + Number(candidate.tokens.has(term)), 0)]));
    // Each distinct query term contributes inverse document frequency. Repeated
    // words cannot inflate a score; exact ties favor more recent segments.
    const chosen = candidates.map(candidate => ({ ...candidate, score: queryTerms.reduce((score, term) =>
      score + (candidate.tokens.has(term) ? 1 / frequencies.get(term) : 0), 0) }))
      .filter(candidate => candidate.score > 0)
      .sort((a, b) => b.score - a.score || numberId(b.row.id, 'S') - numberId(a.row.id, 'S'))
      .slice(0, Math.min(limit, 2)).map(candidate => candidate.row)
      .sort((a, b) => numberId(a.id, 'S') - numberId(b.id, 'S'));
    const wanted = new Set(chosen.flatMap(row => row.evidence_ids));
    const records = this.#state.records.filter(row => wanted.has(row.evidence_id));
    // Two complete segments hold at most eight existing evidence records.
    return clone({ segments: chosen, records, evidence_ids: records.map(row => row.evidence_id) });
  }

  view(currentFrameId, evidenceIds = []) {
    if (currentFrameId !== null && currentFrameId !== undefined) numberId(currentFrameId, 'F');
    array(evidenceIds, 96, 'requested evidence IDs');
    evidenceIds.forEach(id => numberId(id, 'E'));
    const requested = [...new Set(evidenceIds)];
    const rows = this.#state.records;
    const selected = new Set(rows.slice(-8).map(row => row.evidence_id));
    // Reserve the normal recent window; add up to eight explicitly requested older
    // records in caller order. Missing/evicted/capped references are made explicit.
    for (const id of requested) {
      if (selected.size >= 16) break;
      if (rows.some(row => row.evidence_id === id)) selected.add(id);
    }
    const currentState = this.#state.current;
    return clone({ status: currentState === null ? 'unavailable'
      : currentState.frame_id === currentFrameId ? 'fresh' : 'stale',
    current_frame_id: currentFrameId ?? null, converted_frame_id: currentState?.frame_id ?? null,
    current: currentState, records: rows.filter(row => selected.has(row.evidence_id)),
    segments: this.#state.segments.slice(-6), lastEvidenceNumber: this.#state.lastEvidenceNumber,
    missing_evidence_ids: requested.filter(id => !selected.has(id)) });
  }
}
