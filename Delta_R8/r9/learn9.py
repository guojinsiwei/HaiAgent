"""Select a semantic action using official outcomes from matched forks.

Only the domain and three pre-fork features reach the policy. The training
fingerprints are used exclusively to reject overlap during evaluation.
"""
from collections import Counter, defaultdict
from hashlib import sha256
import re


ACTIONS = ('deepen', 'contrast')
FEATURES = {'memory': ('applicable', 'recheck', 'none'),
            'progress': ('advancing', 'blocked', 'unknown'),
            'rival': ('ready', 'deferred', 'none')}
MIN_GROUPS = 2


def _require(condition, msg):
    if not condition:
        raise ValueError(msg)


def _features(f):
    return (isinstance(f, dict) and set(f) == set(FEATURES)
            and all(f[k] in valid for k, valid in FEATURES.items()))


def choose(model, domain, features):
    if not _features(features):
        return 'continue'
    actions = [r['action'] for r in model['rules']
               if r['domain'] == domain and r['when'] == features]
    _require(not actions or (len(actions) == 1 and actions[0] in ACTIONS), 'invalid policy')
    return actions[0] if actions else 'continue'


def _validated(rows, split, model=None):
    train = split == 'train'
    index = {k: set() for k in ('tasks', 'groups', 'openings')}
    if not train:
        prior = model.get('training')
        _require(isinstance(prior, dict) and all(isinstance(prior.get(k), list) for k in index),
                 'missing training identities')
    for r in rows:
        _require(r.get('split') == split, 'incorrect split')
        _require(all(isinstance(r.get(k), str) and r[k].strip() == r[k] and r[k]
                     for k in ('domain', 'group', 'task')), 'invalid identity')
        _require(isinstance(r.get('opening'), str) and re.fullmatch('[0-9a-f]{64}', r['opening']),
                 'invalid opening')
        _require(_features(r.get('features')), 'unexpected pre-fork features')
        for k, seen in index.items():
            fingerprint = sha256(r[k[:-1]].encode()).hexdigest()
            _require(k == 'groups' or fingerprint not in seen, 'duplicate '+k)
            _require(train or fingerprint not in prior[k], 'training overlap: '+k)
            seen.add(fingerprint)
        expected = {'control': 'continue'}
        if train:
            expected.update({k: k for k in ACTIONS})
        else:
            expected['learned'] = choose(model, r['domain'], r['features'])
        for name, action in expected.items():
            arm = r.get(name)
            _require(isinstance(arm, dict) and arm.get('action') == action, 'missing or wrong '+name)
            _require(arm.get('opening') == r['opening'] and all(
                arm.get(k, r[k]) == r[k] for k in ('task', 'domain', 'group', 'split', 'features')),
                'mismatched fork')
            _require(arm.get('status') in ('scored', 'error'), 'unresolved arm')
            if arm['status'] == 'scored':
                _require(type(arm.get('score')) in (int, float) and arm['score'] in (0, 1),
                         'expected official binary score')
            if name == 'learned' and action == 'continue':
                control = r['control']
                _require(arm.get('reused', 'control') == 'control' and all(
                    arm.get(k) == control.get(k) for k in ('status', 'score', 'job', 'experiment')),
                    'fallback must reuse its own control')
            else:
                _require(not arm.get('reused'), 'unexpected reuse')
    return {k: sorted(v) for k, v in index.items()}


def _votes(pairs):
    return {a: sum(int(r[a]['score'])-int(r['control']['score']) for r in pairs) for a in ACTIONS}


def _winner(net):
    a, b = ACTIONS
    # Continue wins ties involving the baseline. If both interventions
    # beat it equally, use the first action in the predeclared order.
    if net[a] > 0 and net[a] >= net[b]:
        return a
    if net[b] > max(0, net[a]):
        return b
    return 'continue'


def fit(rows):
    rows = list(rows)
    training = _validated(rows, 'train')
    pools = defaultdict(list)
    for r in rows:
        # One common denominator for the two comparisons with Continue.
        if all(r[k]['status'] == 'scored' for k in ('control', *ACTIONS)):
            f = r['features']
            pools[r['domain'], f['memory'], f['progress']].append(r)
    rules, buckets = [], []
    for (domain, memory, progress), pool in sorted(pools.items()):
        pooled = _votes(pool)
        groups = len({r['group'] for r in pool})
        for rival in FEATURES['rival']:
            when = dict(memory=memory, progress=progress, rival=rival)
            local = [r for r in pool if r['features']['rival'] == rival]
            support = len({r['group'] for r in local})
            net = _votes(local)
            action, scope = 'continue', 'sparse'
            if support >= MIN_GROUPS:
                action, scope = _winner(net), 'exact'
            elif groups >= MIN_GROUPS:
                # Drop only rival availability. Never overwrite contradictory
                # local evidence or a tie with baseline with a pooled preference.
                action, scope = _winner(pooled), 'shared_progress'
                if local and action != _winner(net):
                    action, scope = 'continue', 'local_conflict'
            buckets.append(dict(domain=domain, when=when, n=len(local), groups=support,
                                net=net, pooled_n=len(pool), pooled_groups=groups,
                                pooled_net=pooled, scope=scope, action=action))
            if action != 'continue':
                rules.append(dict(domain=domain, when=when, action=action, preference={}))
    matched = sum(len(v) for v in pools.values())
    return dict(rules=rules, training=training, audit=dict(assigned=len(rows), matched=matched,
                incomplete=len(rows)-matched, min_groups=MIN_GROUPS, buckets=buckets))


def _report(rows):
    pairs = [r for r in rows if r['control']['status'] == r['learned']['status'] == 'scored']
    n = len(pairs)
    counts = Counter(int(r['learned']['score'])-int(r['control']['score']) for r in pairs)
    passes = {k: sum(int(r[k]['score']) for r in pairs) for k in ('control', 'learned')}
    actions = Counter(r['learned']['action'] for r in rows)
    net = counts[1]-counts[-1]
    return dict(assigned=len(rows), matched=n, incomplete=len(rows)-n,
                wins=counts[1], losses=counts[-1], ties=counts[0], net_gain=net,
                pass_delta=net/n if n else None, passes=passes,
                success_rate={k: v/n if n else None for k, v in passes.items()},
                actions=dict(actions), fallbacks=actions['continue'],
                interventions=len(rows)-actions['continue'], eligible=n == len(rows) and net > 0)


def evaluate(rows, model):
    rows = list(rows)
    _validated(rows, 'validation', model)
    report = _report(rows)
    report['by_domain'] = {d: _report([r for r in rows if r['domain'] == d])
                           for d in sorted({r['domain'] for r in rows})}
    return report
