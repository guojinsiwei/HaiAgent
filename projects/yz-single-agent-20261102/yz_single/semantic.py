"""Task-local semantic exploration state; the sole model supplies judgments."""
import copy
import json
import re


def require(ok, message):
    if not ok:
        raise ValueError(message)


def text(value):
    return isinstance(value, str) and 0 < len(value) <= 4000


def texts(values, maximum=16):
    return isinstance(values, list) and len(values) <= maximum and all(text(v) for v in values)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z][A-Za-z0-9_-]{0,47}', value)


def check_conditions(check, memory, frame):
    require(set(check) in ({'id', 'conditions'}, {'id', 'conditions', 'applicable'}),
            'memory check needs per-condition judgments; no independent summary reason')
    rows = copy.deepcopy(check['conditions']); expected = memory['when']
    require(isinstance(rows, list) and len(rows) == len(expected), 'cover every applicability condition')
    require(all(isinstance(row, dict) and set(row) == {'condition', 'status', 'reason', 'frame_ids'}
                for row in rows), 'condition check schema')
    require([row['condition'] for row in rows] == expected, 'copy the original applicability conditions exactly, in order')
    for row in rows:
        # This exact program-owned symbol means the actual current frame; never
        # reinterpret a stale/unknown F ID, and preserve the original raw return.
        if row.get('frame_ids') == ['CURRENT_FRAME']:
            row['frame_ids'] = [frame]
        require(row['status'] in ('met', 'not_met', 'unknown') and text(row['reason']) and
                row['frame_ids'] == [frame], 'condition judgments need current screenshot and explicit uncertainty')
    applicable = all(row['status'] == 'met' for row in rows)
    require('applicable' not in check or type(check['applicable']) is bool and check['applicable'] == applicable,
            'applicable contradicts per-condition judgments; it is computed by the controller')
    return {'id': check['id'], 'conditions': copy.deepcopy(rows), 'applicable': applicable}


class Exploration:
    def __init__(self):
        self.routes = {}
        self.memories = {}
        self.state = {'facts': [], 'unknowns': []}
        self.selection = None
        self.provenance = {}

    def context(self, evidence, frame):
        return copy.deepcopy({'state': self.state, 'routes': list(self.routes.values()),
            'experiences': list(self.memories.values()), 'previous_selection': self.selection,
            'evidence': evidence, 'current_frame': frame,
            'experience_provenance': self.provenance,
            'attribution': 'semantic entries are single-model interpretations, not official scores'})

    def update(self, value, evidence, frame, supplied_frames=None):
        require(isinstance(value, dict) and set(value) == {
            'state', 'feedback', 'routes', 'selection', 'experiences', 'completion'}, 'semantic schema')
        draft = copy.deepcopy(self)
        frames = set(supplied_frames or [frame])
        def refs(ids, nonempty=False, screenshots=False):
            require(texts(ids) and len(ids) == len(set(ids)) and
                    (bool(ids) or not nonempty) and all(i in evidence or screenshots and i in frames for i in ids), 'unknown/missing evidence')
        state = value['state']
        require(isinstance(state, dict) and set(state) == {'facts', 'unknowns'} and
                texts(state['facts']) and texts(state['unknowns']), 'semantic state')
        feedback = value['feedback']
        require(isinstance(feedback, dict) and set(feedback) == {'outcome', 'reason', 'evidence_ids'} and
                feedback['outcome'] in ('progress', 'stalled', 'contradicted', 'unknown') and text(feedback['reason']), 'feedback')
        refs(feedback['evidence_ids'], feedback['outcome'] != 'unknown', screenshots=True)
        require(feedback['outcome'] == 'unknown' or any(i in evidence for i in feedback['evidence_ids']),
                'action progress requires an actual E transition, not a screenshot alone')
        latest = {i for i, e in evidence.items() if e.get('frame_ids', [])[-1:] == [frame]}
        require(feedback['outcome'] == 'unknown' or not latest or
                bool(set(feedback['evidence_ids']) & latest), 'feedback must address the latest observed action')
        require(isinstance(value['routes'], list) and 1 <= len(value['routes']) <= 8, 'routes required')
        ids = set()
        for r in value['routes']:
            require(isinstance(r, dict) and set(r) == {'id', 'description', 'preconditions', 'steps', 'status', 'reason', 'evidence_ids'}, 'route schema')
            require(identifier(r['id']) and r['id'] not in ids and text(r['description']) and
                    texts(r['preconditions']) and texts(r['steps']) and r['steps'] and
                    r['status'] in ('candidate', 'active', 'rejected', 'completed') and text(r['reason']), 'route value')
            refs(r['evidence_ids'], screenshots=True); ids.add(r['id']); draft.routes[r['id']] = copy.deepcopy(r)
        require(len(draft.routes) <= 32, 'route archive full; retain task-local bounded state')
        selection = value['selection']
        require(isinstance(selection, dict) and set(selection) == {'route_id', 'reason', 'memory_checks'}, 'selection schema')
        require(selection['route_id'] in draft.routes and draft.routes[selection['route_id']]['status'] == 'active' and
                text(selection['reason']), 'select an active route')
        checks = selection['memory_checks']; seen = set()
        experiences = value['experiences']
        require(isinstance(experiences, list) and len(experiences) <= 8, 'experiences limit')
        proposed = {m.get('id'): m for m in experiences if isinstance(m, dict) and isinstance(m.get('id'), str)}
        require(isinstance(checks, list) and len(checks) <= 32, 'memory checks')
        normalized_checks = []
        for c in checks:
            require(isinstance(c, dict) and identifier(c.get('id')) and
                    (c['id'] in self.memories or c['id'] in proposed) and c['id'] not in seen,
                    'memory applicability needs a known unique experience')
            # Existing conditions are anchored to the input memory, so rewriting
            # an experience this turn cannot broaden the condition being checked.
            reference = self.memories.get(c['id'], proposed.get(c['id']))
            require(isinstance(reference.get('when'), list) and reference['when'], 'experience conditions required')
            normalized_checks.append(check_conditions(c, reference, frame))
            # Proposed entries are validated below before the transaction commits.
            seen.add(c['id'])
        require({i for i, m in self.memories.items() if m['status'] == 'active'} <= seen,
                'check every active experience for applicability')
        seen = set()
        for m in experiences:
            require(isinstance(m, dict) and set(m) == {'id', 'claim', 'when', 'outcome', 'status', 'reason', 'evidence_ids'}, 'experience schema')
            require(identifier(m['id']) and m['id'] not in seen and text(m['claim']) and texts(m['when']) and m['when'] and
                    m['outcome'] in ('useful', 'ineffective', 'uncertain') and m['status'] in ('active', 'invalidated') and text(m['reason']), 'experience value')
            refs(m['evidence_ids'], True)
            if m['outcome'] == 'useful':
                require(all(evidence[i]['receipt']['status'] != 'failure' for i in m['evidence_ids']), 'failed action cannot certify useful experience')
            seen.add(m['id']); draft.memories[m['id']] = copy.deepcopy(m)
            sources = draft.provenance.setdefault(m['id'], [])
            record = {'observed_at_frame': frame, 'evidence': {i: copy.deepcopy(evidence[i]) for i in m['evidence_ids']},
                      'claim': m['claim'], 'when': copy.deepcopy(m['when']), 'outcome': m['outcome'], 'status': m['status']}
            if not sources or sources[-1] != record:
                sources.append(record)
            draft.provenance[m['id']] = sources[-8:]
        require(feedback['outcome'] not in ('stalled', 'contradicted') or any(
            set(m['evidence_ids']) & set(feedback['evidence_ids']) for m in experiences),
            'persist a narrowly conditioned experience for observed failed-route feedback')
        require(len(draft.memories) <= 32, 'experience archive full')
        require(all(not c['applicable'] or draft.memories[c['id']]['status'] == 'active'
                    for c in normalized_checks), 'cannot use experience invalidated this turn')
        completion = value['completion']
        require(isinstance(completion, dict) and set(completion) == {'status', 'reason', 'frame_ids'} and
                completion['status'] in ('continue', 'success', 'failure') and text(completion['reason']) and
                completion['frame_ids'] == [frame], 'completion needs current screenshot')
        draft.state = copy.deepcopy(state); draft.selection = copy.deepcopy(selection)
        draft.selection['memory_checks'] = normalized_checks
        return draft


def split_response(response):
    # Only this explicitly delimited block is semantic state. Never execute it.
    pattern = r'\A\s*(?:# Step \d+:\s*)?## Semantic[ \t]*\r?\n'
    match = re.match(pattern, response, re.S)
    require(match is not None, 'missing single Semantic JSON block')
    def unique(pairs):
        result = {}
        for k, v in pairs:
            require(k not in result, 'duplicate semantic key')
            result[k] = v
        return result
    body = response[match.end():].lstrip()
    decoder = json.JSONDecoder(object_pairs_hook=unique,
                              parse_constant=lambda _: require(False, 'nonfinite JSON'))
    if body.startswith('```json'):
        fenced = re.match(r'```json[ \t]*\r?\n(.*?)\r?\n```[ \t]*(?:\r?\n|\Z)', body, re.S)
        require(fenced is not None, 'incomplete fenced semantic JSON')
        value = decoder.decode(fenced[1]); native = body[fenced.end():].lstrip()
    else:
        require(body.startswith('{'), 'expected semantic JSON object')
        value, end = decoder.raw_decode(body); native = body[end:].lstrip()
    require(isinstance(value, dict) and native.startswith('## '), 'missing native OpenCUA sections')
    require('## Semantic' not in native, 'multiple semantic blocks')
    return value, native
