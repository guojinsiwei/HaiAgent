"""Train the execution format from audited R8.2 solver requests only.

The only selectable change is grounded_direct in a domain. It replaces Bash
label requests with a real definition or a known API measurement. Reward,
route choice and the independent receipt verifier stay outside this fit.
"""
from collections import Counter, defaultdict


DOMAINS = ('appworld', 'swegym')
MIN_GROUPS = 2


def _stats(samples):
    groups = {group for group, _ in samples}
    delivered = len(samples)
    observed = sum(b['observed'] for _, b in samples)
    return dict(wire=delivered, groups=len(groups), observed=observed,
                unmatched=delivered-observed,
                unmatched_groups=len({g for g, b in samples if not b['observed']}),
                reviewed=sum(bool(b.get('reviewed')) for _, b in samples),
                followed=sum(bool(b.get('followed')) for _, b in samples),
                without_checks=sum(not b.get('checks') for _, b in samples),
                checks=dict(Counter(c for _, b in samples for c in b.get('checks', []))))


def fit(rows):
    """Refit from cumulative, unique training pairs. A verified Bash match
    retires that domain's zero-match rule on the next fit.
    """
    seen, skipped, samples = set(), Counter(), defaultdict(list)
    for r in rows:
        domain = r.get('domain')
        if r.get('split') != 'train' or domain not in DOMAINS:
            raise ValueError('expected a training row')
        if not all(isinstance(r.get(k), str) and r[k].strip() for k in ('task', 'group')):
            raise ValueError('missing identity')
        key = domain, r['task']
        if key in seen:
            raise ValueError('duplicate task')
        seen.add(key)
        b = r['candidate']
        for arm in (r.get('control', {}), b):
            if any(arm.get(k, r[k]) != r[k] for k in ('split', 'domain', 'task', 'group')):
                raise ValueError('mixed assignment')
        if b.get('status') != 'scored' or r.get('control', {}).get('status', 'scored') != 'scored':
            skipped['incomplete'] += 1
            continue
        trial = b.get('trial')
        if trial is None:
            skipped['no_trial'] += 1
            continue
        if b.get('delivered') is not True or b.get('in_solver_request') is not True:
            skipped['not_on_wire'] += 1
            continue
        if trial.get('format')=='direct':
            skipped['new_contract'] += 1
            continue
        tool = trial.get('tool')
        checks = b.get('checks', [])
        if tool not in ('read', 'grep', 'bash') or type(b.get('observed')) is not bool:
            raise ValueError('invalid probe record')
        if not isinstance(checks, list) or not all(isinstance(c, str) for c in checks):
            raise ValueError('invalid checks')
        if not b['observed'] and any(c in ('covered', 'labelled') for c in checks):
            raise ValueError('positive receipt missing observation')
        samples[domain, tool].append((r['group'], b))

    direct, domains = [], {}
    for domain in DOMAINS:
        tools = {tool: _stats(samples[domain, tool]) for tool in ('bash', 'grep', 'read')}
        domains[domain] = tools
        bash = tools['bash']
        if bash['unmatched_groups'] >= MIN_GROUPS and not bash['observed']:
            direct.append(domain)
    return dict(direct=direct, audit=dict(tasks=len(seen), skipped=dict(skipped),
                min_groups=MIN_GROUPS, domains=domains))
