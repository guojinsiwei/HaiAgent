"""Deterministic training schedules. Historical scores only affect sampling."""
from collections import Counter, defaultdict
from fractions import Fraction
from hashlib import sha256

DOMAINS = ('swegym', 'appworld')


def _family(task):
    # A frozen holdout can be absent from the subset with locally cached images.
    domain, _, name = task.partition(':')
    if domain == 'appworld':
        return 'appworld:' + name.rsplit('_', 1)[0].lower()
    if domain == 'swegym':
        return 'swegym:' + name.rsplit('-', 1)[0].replace('__', '/', 1).lower()
    return None


def choose(available, inventory, sizes, seed):
    """Return fresh train rows in fixed batches, before seeing any new results.

    Deals slots round-robin across batches so rare disputed tasks do not all
    go to generation one. Group difficulty gives each distinct task one vote.
    """
    if not sizes or any(type(n) is not int or n <= 0 or n % 2 for n in sizes):
        raise ValueError('expected positive even batch sizes')
    rows = list(available)
    if len({r['id'] for r in rows}) != len(rows):
        raise ValueError('duplicate task in available manifest')
    history = inventory['rows']
    held = set(inventory.get('holdout', []))
    held.update(r['id'] for r in rows if r['split'] != 'train')
    held.update(h['task'] for h in history if h.get('split', 'train') != 'train')
    blocked = {_family(t) for t in held}
    blocked.update(r['group'].lower() for r in rows if r['id'] in held)
    blocked.update(h['group'].lower() for h in history if h['task'] in held)
    eligible = {r['id']: r for r in rows if r['split'] == 'train' and r['id'] not in held
                and r['group'] and r['group'].lower() not in blocked and r['benchmark'] in DOMAINS}

    evidence = defaultdict(list)
    groups = defaultdict(set)
    for h in history:
        task, group = h['task'], h['group']
        if task in held or group.lower() in blocked:
            continue
        if task in eligible and group != eligible[task]['group']:
            raise ValueError('historical task group differs from manifest')
        if type(h.get('score')) is not int or h['score'] not in (0, 1):
            raise ValueError('expected official binary training grades')
        evidence[task].append(h['score'])
        groups[group].add(task)
    rates = {t: Fraction(sum(v), len(v)) for t, v in evidence.items()}
    group_rates = {g: sum(rates[t] for t in tasks) / len(tasks) for g, tasks in groups.items()}
    quality = {}
    for t, row in eligible.items():
        p = group_rates.get(row['group'])
        disputed = t in rates and 0 < rates[t] < 1
        moderate = p is not None and 3 <= 10*p <= 7
        quality[t] = (0 if disputed else 1 if moderate else 2,
                      abs(p - Fraction(1, 2)) if p is not None else 1,
                      sha256(f'{seed}\0{t}'.encode()).digest())

    batches = [[] for _ in sizes]
    used = Counter()
    for domain in DOMAINS:
        pool = {t for t in eligible if eligible[t]['benchmark'] == domain}
        if len(pool) < sum(sizes)//2:
            raise ValueError('insufficient distinct training tasks for ' + domain)
        for slot in range(max(sizes)//2):
            for i, size in enumerate(sizes):
                if slot >= size//2:
                    continue
                local = Counter(r['group'] for r in batches[i])

                def rank(t):
                    tier, distance, tie = quality[t]
                    group = eligible[t]['group']
                    return local[group], tier, used[group], distance, tie, t

                task = min(pool, key=rank)
                pool.remove(task)
                batches[i].append(eligible[task])
                used[eligible[task]['group']] += 1
    # Interleave domains and alternate which one goes first.
    out = []
    for i, batch in enumerate(batches):
        n = len(batch)//2
        halves = (batch[:n], batch[n:])
        out.append([r for pair in zip(*halves[::1 if i%2 == 0 else -1]) for r in pair])
    return out
