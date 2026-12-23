"""Verified decision points from locked R11 training journals.

The caller checks the inventory, journal hash and training split. A returned row
is one assignment. Compare distinct actions only within one key and only after
checking that pre-action features agree. Never condition on later compliance.
"""
import hashlib
import json


# R6 lacks same-build controls. R8 matched initial states but intervened later,
# at different anchors. R10 has no equivalent paired checkpoint receipt.
SOURCES = {
    '2efff98432a60382b286f2bd14a326a1f7e3ad88525dac3aa2518faf2bc2ad9b': 'r52',
    'c0d503aa7f5700a6cef8464b5a6c371012338d53ff513621e423e104aada8c3d': 'r7',
    'e324253d9b8419f4ddf220e13fffc81b464f2bd3f743594b0f267237467bbe28': 'r71',
    'ec9078143a5693b7410ca1dc1662c615e17c09edd073d32a75acd27bd0d33c8f': 'r9',
}


def _sha(obj, *, sort=True):
    raw = json.dumps(obj, ensure_ascii=False, separators=(',', ':'), sort_keys=sort)
    return hashlib.sha256(raw.encode()).hexdigest()


def _read(path):
    return json.loads(path.read_bytes())


def _require(ok, message):
    if not ok:
        raise ValueError('fork verification: ' + message)


def _one(events, name):
    pair, = ((i, e) for i, e in enumerate(events) if e['event'] == name)
    return pair


def identify(r, audit, events):
    """Return an anonymous checkpoint, assigned action and exclusive history bound."""
    version = SOURCES.get(r['source'])
    if not version:
        return None
    child = r['arm'] == 'child'
    path = audit / ('prefix-proof.json' if child else 'tape.json')
    if not child and not path.is_file():  # Some parents finished before routing.
        return None
    p = _read(path)
    j = _read(audit.parent / 'job.json')
    pin = _read(audit / 'pair-identity.json')
    wire = _read(audit / 'pair-transport.json')
    result = _read(audit.parent / 'result.json')
    grade = _read(audit / 'official.json')
    _require(j['id'] == r['job'] and j['split'] == 'train' and
             j['benchmark'] == r['domain'] and j['policyId'] == r['policy'] and
             all(j[k] == r[k] for k in ('task', 'group', 'source', 'arm')) and
             all(j[k] == pin[k] for k in ('source', 'policyId', 'policy', 'workerId')) and
             all(j[k] == pin[k] == p[k] == wire[k] for k in ('task', 'arm', 'experiment')),
             'job identity')
    _require(grade['id'] == r['task'] and grade['score'] == result['score'] == r['score'] in (0, 1)
             and wire['ok'] and not wire['unsettled'] and not (audit / 'provider-stop.json').exists(),
             'grade or transport')
    # Compare disclosed model identity across all roles, independently of how
    # many calls were made or which extra roles the intervention triggered.
    versions = {tuple(v[k] for k in ('endpoint', 'requested', 'returned', 'version',
                                     'snapshot', 'fingerprint')) for v in wire['versions']}
    if len(versions) != 1:
        return None
    model, = versions
    if not model[0] or model[1] != model[2] or model[1] != pin['route']['model']:
        return None
    state = p['state']
    n = p['logical_count']
    _require(_sha(state, sort=False) == p['state_sha256'] and state['route'] == pin['route'],
             'opening state')
    if child:
        _require(p['verified'] and p['first_paid_logical'] == j['prefix_requests'] + 1,
                 'replayed prefix')
    else:
        _require(r['arm'] == 'parent' and len(p['tape']) == n and
                 _sha(p['tape'], sort=False) == p['prefix_sha256'], 'parent prefix')

    line, decision = _one(events, 'train_decision')
    _require(decision['state'] == state['decision_state'] and decision['route'] == state['active']
             and all(decision[k] == state[k] for k in ('revision', 'rivals')), 'decision state')
    action = decision['action']
    anchor = None
    if version == 'r52':
        _require(j['policy'][decision['state']] == action, 'opening assignment')
    elif version in ('r7', 'r71'):
        index, selected = _one(events, 'r7_decision')
        _require(selected['at'] == 'opening' and selected['action'] == action and
                 index == line + 1, 'r7 opening')
    else:
        # R9 replays the native opening and then a longer shared tail. Cut at
        # fork9_ready, including controls which never emit fork9_selected.
        proof = _read(audit / 'fork9-proof.json')
        line, ready = _one(events, 'fork9_ready')
        _require(child and action == 'native' and proof['verified'] and
                 all(proof[k] == j[k] for k in ('task', 'experiment', 'arm')) and
                 all(proof[k] == ready[k] for k in ('opening', 'view', 'action')) and
                 ready['action'] == j['policy']['r6']['r7']['arm'], 'r9 checkpoint')
        anchor = [proof['opening'], proof['view']]
        n = proof['number'] - 1
        with (audit / 'provider-events.jsonl').open('rb') as stream:
            first = next(e for e in map(json.loads, stream) if e['event'] == 'request')
        role = 'solver' if ready['action'] == 'continue' else 'semantic_planner'
        _require(first['experiment'] == j['experiment'] and first['logical_request'] == n + 1
                 and first['role'] == proof['first'] == role, 'r9 first request')
        action = 'native' if ready['action'] == 'continue' else ready['action']
    _require(action in ('native', 'contrast', 'deepen') and
             n == sum(e['event'] == 'request_admitted' for e in events[:line]) and
             (not child or n == j['prefix_requests']), 'decision boundary')
    config = {k: v for k, v in pin['config'].items() if k != 'trainingPolicy'}
    origin = p.get('origin', {}).get('experiment', p['experiment'])
    key = _sha([r['source'], r['task'], j['workerId'], result['environment'], config,
                pin['roleConfig'], model, origin, p['prefix_sha256'], p['state_sha256'], n, anchor])
    return dict(key=key, action=action, line=line, version=version)
