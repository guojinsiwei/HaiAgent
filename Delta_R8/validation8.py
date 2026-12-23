"""Freeze a training-only comparator and report untouched R8 validation tasks.

Costs include each arm's logical prefix. An identical reused arm has the source
score and logical cost but creates no additional run or independent evidence.
"""
from collections import Counter

DOMAINS = ('appworld', 'swegym')
OPTIONS = ('deepen', 'contrast')
ARMS = ('control', 'fixed', 'learned')


def _check(ok, msg):
    if not ok:
        raise ValueError(msg)


def _verified(rows, split, arms):
    seen = set()
    result = []
    for r in rows:
        key = (r['domain'], r['task'])
        _check(r['split'] == split and key[0] in DOMAINS and key[1] and r['group'], 'wrong split or task')
        _check(key not in seen, 'duplicate task')
        seen.add(key)
        for k in arms:
            a = r[k]
            _check(all(a.get(q, r[q]) == r[q] for q in ('split', 'task', 'group', 'domain')), 'mixed arms')
            _check(a['status'] in ('scored', 'error', 'pending'), 'invalid status')
            if a['status'] == 'scored':
                _check(type(a['score']) in (int, float) and a['score'] in (0, 1) and
                       type(a['tokens']) is int and a['tokens'] > 0, 'invalid score or cost')
                if split == 'validation':
                    _check(a.get('actual') in (*OPTIONS, 'continue', None)
                           and type(a.get('observed')) is bool, 'invalid action trace')
            if a.get('reused'):
                src = a['reused']
                _check(k == 'learned' and src in ('control', 'fixed'), 'invalid reuse')
                _check(all(a.get(q) == r[src].get(q) for q in
                           ('status', 'score', 'tokens', 'actual', 'features', 'observed')), 'reuse drift')
        result.append(r)
    return result


def _paired(rows, base, other):
    return [r for r in rows if r[base]['status'] == r[other]['status'] == 'scored']


def _compare(rows, base, other):
    paired = _paired(rows, base, other)
    joint = [r for r in paired if r[base]['score'] == r[other]['score'] == 1]
    wins = sum(r[base]['score'] < r[other]['score'] for r in paired)
    losses = sum(r[base]['score'] > r[other]['score'] for r in paired)
    tokens = {k:sum(r[k]['tokens'] for r in paired) for k in (base, other)}
    both = {k:sum(r[k]['tokens'] for r in joint) for k in (base, other)}
    return dict(matched=len(paired), wins=wins, losses=losses,
                passes={k:sum(r[k]['score'] for r in paired) for k in (base, other)},
                pass_delta=(wins-losses)/len(paired) if paired else None,
                tokens=tokens, saving=1-tokens[other]/tokens[base] if paired else None,
                common=len(joint), common_tokens=both,
                common_saving=1-both[other]/both[base] if joint else None)


def fixed_audit(pairs):
    """Compare by assigned action. Never drop abstentions or no-opportunity pairs."""
    rows = _verified(pairs, 'train', ('control','candidate'))
    for r in rows:
        _check(r['control']['action']=='continue' and r['candidate']['action'] in OPTIONS,
               'unregistered assignment')
    return {d:{act:_compare([r for r in rows if r['domain']==d and r['candidate']['action']==act],
                            'control','candidate') for act in OPTIONS} for d in DOMAINS}


def fixed(pairs):
    """Accuracy gain, then common-pass savings. A tie or no data defaults to deepen."""
    def rank(s):
        return (bool(s['matched']), s['pass_delta'] or 0, bool(s['common']), s['common_saving'] or 0)
    return {d:max(OPTIONS,key=lambda a:rank(data[a])) for d,data in fixed_audit(pairs).items()}


def _witness(r, base):
    """Require the assigned choice to differ on a real opportunity, before grading."""
    a, b = r[base], r['learned']
    if b.get('reused') == base or not b.get('features') or a.get('actual') == b.get('actual'):
        return False
    # Absence of a fixed-arm decision can reflect trajectory drift even if
    # the two policies always choose the same action when eligible.
    if base == 'fixed' and a.get('actual') not in OPTIONS:
        return False
    if b.get('actual') in OPTIONS:
        return b['observed']
    return base == 'fixed' and b.get('actual') == 'continue' and a['observed']


def evaluate(rows):
    rows = _verified(rows, 'validation', ARMS)
    full = [r for r in rows if all(r[k]['status']=='scored' for k in ARMS)]
    common = [r for r in full if all(r[k]['score']==1 for k in ARMS)]
    arms = {}
    for k in ARMS:
        arms[k] = dict(statuses=dict(Counter(r[k]['status'] for r in rows)),
                       passes=sum(r[k]['score'] for r in full),
                       tokens=sum(r[k]['tokens'] for r in full),
                       common_tokens=sum(r[k]['tokens'] for r in common),
                       observed=sum(r[k]['observed'] for r in full),
                       actions=dict(Counter(r[k].get('actual') or 'no_opportunity' for r in full)),
                       reused=dict(Counter(r[k]['reused'] for r in full if r[k].get('reused'))))
    comparisons = {b+'_vs_'+a:_compare(rows,a,b) for a,b in
                   [('control','fixed'), ('control','learned'), ('fixed','learned')]}
    reasons = []
    if len(full) != len(rows) or len(full) < 8:
        reasons.append('incomplete_validation')
    if not any(r['learned'].get('actual') in OPTIONS and r['learned']['observed'] for r in full):
        reasons.append('no_observed_learned_intervention')
    for k in ('control','fixed'):
        s = comparisons['learned_vs_'+k]
        distinct = [r for r in full if _witness(r,k)]
        gains = [r for r in distinct if r['learned']['score'] > r[k]['score']]
        cheaper = [r for r in distinct if r['learned']['score']==r[k]['score']==1
                   and r['learned']['tokens'] < r[k]['tokens']]
        s.update(distinct=len(distinct), distinct_wins=len(gains), distinct_cheaper=len(cheaper))
        if s['losses']:
            reasons.append('regression_vs_'+k)
        elif not distinct:
            reasons.append('no_distinct_choice_vs_'+k)
        elif s['wins']:
            if not gains:
                reasons.append('unlinked_gain_vs_'+k)
        elif not (len({r['group'] for r in cheaper}) >= 2 and s['common_saving'] >= .05 and s['saving'] >= 0):
            reasons.append('insufficient_efficiency_vs_'+k)
    return dict(assigned=len(rows), matched=len(full), arms=arms, common=len(common),
                comparisons=comparisons, recommendation=dict(eligible=not reasons, reasons=reasons,
                decision='retain_parent' if reasons else 'candidate_for_replication'))
