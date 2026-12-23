"""Learn how to express a proposed check, independently of route rewards.

Inputs are audited training pairs. An observed receipt is a match to a proposal.
It does not establish that the proposal changed the solver's behavior. Optional
adoption labels must be verified separately by the caller.
"""
import re


TARGETS = ('grep', 'script_path')
FORMS = TARGETS + ('read', 'other')
MIN_GROUPS = 2


def form(trial):
    if trial is None:
        return None
    if not isinstance(trial, dict):
        raise ValueError('invalid trial')
    tool, locator = trial.get('tool'), trial.get('locator')
    if tool not in ('grep', 'read', 'bash', 'glob') or not isinstance(locator, str) or not locator.strip():
        raise ValueError('invalid tool or locator')
    if tool in ('grep', 'read'):
        return tool
    if tool == 'bash' and re.fullmatch(r'/app/[-\w.]+\.py', locator.strip()):
        return 'script_path'
    return 'other'


def _summary(checks):
    n = len(checks)
    observed = sum(b['observed'] for _, b in checks)
    labels = [b['adopted'] for _, b in checks if b.get('adopted') is not None]
    return dict(delivered=n, groups=len({g for g, _ in checks}),
                observed=observed, unmatched=n-observed,
                observation_rate=observed/n if n else None,
                adoption_labeled=len(labels), adopted=sum(labels) if labels else None,
                adoption_rate=sum(labels)/len(labels) if labels else None)


def fit(rows):
    """Rebuild cumulative hints. A later match retires the corresponding hint."""
    seen, groups = set(), {name: [] for name in FORMS}
    incomplete = undelivered = 0
    for r in rows:
        if r.get('split') != 'train' or r.get('domain') not in ('swegym', 'appworld'):
            raise ValueError('training pairs only')
        if not all(isinstance(r.get(k), str) and r[k].strip() for k in ('task', 'group')):
            raise ValueError('missing task or group')
        key = r['domain'], r['task']
        if key in seen:
            raise ValueError('duplicate pair')
        seen.add(key)
        a, b = r['control'], r['candidate']
        for arm in (a, b):
            if any(arm.get(k, r[k]) != r[k] for k in ('split', 'domain', 'group', 'task')):
                raise ValueError('mixed pair')
            if arm.get('status') not in ('scored', 'pending', 'error'):
                raise ValueError('invalid status')
        if a['status'] != 'scored' or b['status'] != 'scored':
            incomplete += 1
            continue
        if type(b.get('delivered')) is not bool or type(b.get('observed')) is not bool:
            raise ValueError('invalid delivery or observation')
        if b.get('adopted') is not None and type(b['adopted']) is not bool:
            raise ValueError('invalid adoption label')
        if not b['delivered']:
            if b['observed'] or b.get('adopted'):
                raise ValueError('receipt without delivery')
            undelivered += 1
            continue
        name = form(b.get('trial'))
        if not name:
            raise ValueError('delivered proposal missing trial')
        groups[name].append(((r['domain'], r['group']), b))
    stats = {k: _summary(v) for k, v in groups.items()}
    rewrite = [k for k in TARGETS if stats[k]['groups'] >= MIN_GROUPS and not stats[k]['observed']]
    totals = _summary([item for values in groups.values() for item in values])
    return dict(rewrite=rewrite, audit=dict(tasks=len(seen), incomplete=incomplete,
                undelivered=undelivered, min_groups=MIN_GROUPS, forms=stats, **totals))


def prequential(waves):
    """Test frozen hints against the next batch before adding it to training.

    Counts describe missed receipt matches, not gains from a counterfactual rewrite.
    """
    history, reports, frozen = [], [], []
    for i, batch in enumerate(waves, 1):
        rows = list(batch)
        audit = fit(rows)['audit']
        hit = sum(audit['forms'][k]['unmatched'] for k in frozen)
        flagged = sum(audit['forms'][k]['delivered'] for k in frozen)
        history.extend(rows)
        updated = fit(history)['rewrite']
        reports.append(dict(batch=i, rewrite=frozen, delivered=audit['delivered'],
                            unmatched=audit['unmatched'], flagged=flagged, hits=hit,
                            false_positives=flagged-hit, missed=audit['unmatched']-hit,
                            after=updated, added=sorted(set(updated)-set(frozen)),
                            retired=sorted(set(frozen)-set(updated))))
        frozen = updated
    return reports
