"""Fit a candidate from randomized R8 training assignments. Never promote it here.

The opening is shared, the midpoint is not. Each trajectory supplies its own
pre-action context. Conditional arm rates use separate denominators. The paired
diagnostic uses the same task's Continue result, even when its context differs.
"""
from collections import Counter, defaultdict
from itertools import product
import re
from statistics import median


DOMAINS = ('appworld', 'swegym')
ACTIONS = ('deepen', 'contrast')
FEATURES = dict(memory=('applicable', 'recheck'), rival=('ready', 'deferred', 'none'),
                progress=('blocked', 'advancing', 'unknown'))
MIN_GROUPS = 2
SAVING = .05


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _state(f):
    if isinstance(f, dict) and all(f.get(k) in v for k, v in FEATURES.items()):
        return {k: f[k] for k in FEATURES}


def choose(model, domain, features):
    state = _state(features)
    if state and domain in DOMAINS:
        for r in model['rules']:
            if r['domain'] == domain and r['when'] == state:
                return dict(action=r['action'], preference={})
    return dict(action='continue', preference={})


def _rows(pairs, exclude=None):
    seen, out = set(), []
    for r in pairs:
        _check(r.get('split') == 'train', 'train rows only')
        _check(r.get('domain') in DOMAINS and all(isinstance(r.get(k), str)
               and r[k].strip() for k in ('task', 'group')), 'bad identity')
        _check(isinstance(r.get('opening'), str) and re.fullmatch('[0-9a-f]{64}', r['opening']),
               'missing opening digest')
        key = r['domain'], r['task']
        _check(key not in seen, 'duplicate randomized assignment')
        seen.add(key)
        a, b = r['control'], r['candidate']
        _check(a['action'] == 'continue' and b['action'] in ACTIONS, 'bad assignment')
        for arm in (a, b):
            for k in ('split', 'task', 'group', 'domain', 'opening'):
                _check(arm.get(k, r[k]) == r[k], 'inconsistent ' + k)
            _check(arm['status'] in ('scored', 'error', 'pending'), 'bad status')
            if arm['status'] != 'scored':
                continue
            _check(type(arm['score']) in (int, float) and arm['score'] in (0, 1) and
                   type(arm['tokens']) is int and arm['tokens'] > 0, 'bad score or tokens')
            _check('features' in arm and (arm['features'] is None or _state(arm['features'])),
                   'invalid pre-action features')
        if b['status'] == 'scored':
            _check(type(b.get('observed')) is bool and (not b['observed'] or b['features']),
                   'invalid observation')
        if r['group'] != exclude:
            out.append(r)
    return sorted(out, key=lambda r: (r['domain'], r['task']))


def _complete(r):
    return r['control']['status'] == r['candidate']['status'] == 'scored'


def _arm(rows, side):
    valid = [r for r in rows if r[side]['status'] == 'scored']
    return dict(n=len(valid), groups=len({r['group'] for r in valid}),
                passes=sum(r[side]['score'] for r in valid),
                tokens=sum(r[side]['tokens'] for r in valid),
                no_opportunity=sum(r[side]['features'] is None for r in valid),
                statuses=dict(Counter(r[side]['status'] for r in rows)))


def _paired(rows):
    """All complete assignments, irrespective of adherence or Continue's state."""
    paired = [r for r in rows if _complete(r)]
    wins = losses = observed = same = native_tokens = new_tokens = 0
    joint = defaultdict(list)
    by_group = defaultdict(list)
    for r in paired:
        a, b = r['control'], r['candidate']
        observed += b['observed']
        same += b['features'] is not None and _state(a['features']) == _state(b['features'])
        diff = b['score'] - a['score']
        by_group[r['group']].append(diff)
        wins += diff > 0
        losses += diff < 0
        if a['score'] == b['score'] == 1:
            native_tokens += a['tokens']
            new_tokens += b['tokens']
            joint[r['group']].append(1 - b['tokens'] / a['tokens'])
    return dict(assigned=len(rows), pairs=len(paired), groups=len(by_group),
                control=_arm(rows, 'control'), candidate=_arm(rows, 'candidate'),
                observed=observed, same_features=same, wins=wins, losses=losses,
                paired_delta=(wins-losses)/len(paired) if paired else None,
                group_wins=sum(sum(v)>0 for v in by_group.values()),
                group_losses=sum(sum(v)<0 for v in by_group.values()),
                common=sum(map(len, joint.values())), common_groups=len(joint),
                common_control_tokens=native_tokens, common_candidate_tokens=new_tokens,
                common_saving=1-new_tokens/native_tokens if native_tokens else None,
                median_group_saving=median(median(v) for v in joint.values()) if joint else None)


def _buckets(features):
    if not features:
        return ()
    m, r, p = (features[k] for k in FEATURES)
    # Narrowest supported context first. Never transfer across memory validity.
    return ((m, r, p), (m, '*', p), (m, '*', '*'))


def _estimate(rows, controls):
    """Each rate conditions on that arm's own state, before any intervention."""
    p = _paired(rows)
    a, b = _arm(controls, 'control'), p['candidate']
    delta = b['passes']/b['n'] - a['passes']/a['n'] if a['n'] else None
    same = sum(r['control']['features'] is None for r in rows)
    p.update(context_control=a, conditional_delta=delta, control_absent=same,
             different_features=len(rows)-same-p['same_features'])
    if min(a['groups'], b['groups']) < MIN_GROUPS:
        return 'sparse', p
    if not p['observed']:
        return 'no_observed_check', p
    if delta < 0 or p['losses'] > p['wins'] or p['group_losses'] > p['group_wins']:
        return 'regression', p
    if p['wins'] > p['losses'] and p['group_wins'] > p['group_losses'] and delta > 0:
        return 'accuracy', p
    if (not p['losses'] and p['common_groups'] >= MIN_GROUPS and
            p['common_saving'] >= SAVING and p['median_group_saving'] >= SAVING and
            b['tokens'] <= p['control']['tokens']):
        return 'efficiency', p
    return 'weak', p


def _fit(rows):
    candidates, rules, assignments = [], [], []
    for domain in DOMAINS:
        subset = [r for r in rows if r['domain'] == domain]
        if not subset:
            continue
        for action in ACTIONS:
            assignments.append(dict(domain=domain, action=action, **_paired(
                [r for r in subset if r['candidate']['action'] == action])))
        treated, controls, eligible = defaultdict(list), defaultdict(list), defaultdict(list)
        for r in subset:
            if not _complete(r):
                continue
            for key in _buckets(r['control']['features']):
                controls[key].append(r)
            for key in _buckets(r['candidate']['features']):
                treated[key, r['candidate']['action']].append(r)
        for (key, action), trials in sorted(treated.items()):
            result, stats = _estimate(trials, controls[key])
            candidates.append(dict(domain=domain, when=dict(zip(FEATURES, key)),
                                   action=action, result=result, stats=stats))
            if result in ('accuracy', 'efficiency'):
                # Rank provisional actions by conservative lift, then joint savings.
                rank = (result == 'accuracy',
                        min(stats['conditional_delta'], stats['paired_delta']),
                        stats['median_group_saving'] or 0, stats['groups'])
                eligible[key].append((rank, action))
        for values in product(*FEATURES.values()):
            state = dict(zip(FEATURES, values))
            for key in _buckets(state):
                if not eligible[key]:
                    continue
                choices = sorted(eligible[key], reverse=True)
                if len(choices) == 1 or choices[0][0] != choices[1][0]:
                    rules.append(dict(domain=domain, when=state, action=choices[0][1], preference={}))
                break
    return dict(rules=rules, audit=dict(stage='candidate_only', tasks=len(rows),
                paired=sum(map(_complete, rows)), assignments=assignments, candidates=candidates))


def fit(pairs, exclude=None):
    """Rebuild on all completed batches, with optional group exclusion."""
    return _fit(_rows(pairs, exclude))


def replay(pairs):
    """Leave one repository/scenario out. Report observed overlap, not imputed grades."""
    rows = _rows(pairs)
    counts = Counter(tasks=len(rows), proposed=0, supported=0, unsupported=0,
                     incomplete=0, no_opportunity=0)
    supported = []
    for held in sorted({r['group'] for r in rows}):
        model = _fit([r for r in rows if r['group'] != held])
        for r in rows:
            if r['group'] != held:
                continue
            if not _complete(r):
                counts['incomplete'] += 1
                continue
            b = r['candidate']
            if b['features'] is None:
                counts['no_opportunity'] += 1
                continue
            action = choose(model, r['domain'], b['features'])['action']
            if action == 'continue':
                continue
            counts['proposed'] += 1
            if action != b['action']:
                counts['unsupported'] += 1
                continue
            counts['supported'] += 1
            supported.append(r)
    return dict(counts, overlapping_assignments=_paired(supported))
