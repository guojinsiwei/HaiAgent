"""Recompute the central comparisons offline from the archived scores and traces."""
from collections import Counter, defaultdict
from pathlib import Path
import json
import sys

HERE = Path(__file__).resolve().parent
R6 = HERE.parents[1]
sys.path.insert(0, str(R6))
from learn61 import fit_review


def read(path):
    return json.loads(path.read_bytes())


def paired(name, pairs):
    common = [(a, b) for a, b in pairs if a['score'] == b['score'] == 1]
    def cost(items):
        n = sum(a['tokens'] for a, _ in items)
        m = sum(b['tokens'] for _, b in items)
        return (n, m, round(100 * (m / n - 1), 2) if n else None)
    print(name, len(pairs), [sum(x['score'] for x in arm) for arm in zip(*pairs)],
          'all', cost(pairs), 'both', len(common), cost(common))


snap = read(HERE / 'snapshot.json')
tb = read(R6.parent / 'experiment_records' / 'tb2-delta2-v8p-expanded-20261214' /
          'final-snapshot-20261214.json')
arms = defaultdict(dict)
for x in tb['rows']:
    if x.get('valid'):
        assert x['arm'] not in arms[x['task']]
        arms[x['task']][x['arm']] = x
v8p = [(t['incumbent'], t['challenger']) for t in arms.values() if len(t) == 2]
paired('v8p', v8p)
print('v8p changed', [b['task'] for a, b in v8p if b['changed']])
savings = sorted(((a['tokens'] - b['tokens'], a['task'], b['changed']) for a, b in v8p), reverse=True)
print('top two', savings[:2], sum(x[0] for x in savings[:2]) / sum(x[0] for x in savings))
paired('v8p sensitivity', [(a, b) for a, b in v8p if a['task'] != 'build-cython-ext'])

rows = read(R6 / 'audit/history-r6.json')['rows']
screen = read(R6 / 'receipts61/screen61.json')
policy = read(R6 / 'validation/receipts/generation-2.json')['policy']
both = []
for x in rows:
    arms = {x[k]['policy'][x['state']]: x[k] for k in ('parent', 'child')}
    if 'native' in arms:
        both.append((arms.pop('native'), next(iter(arms.values()))))
paired('native vs other', both)
totals = snap['actions']['train']
assert len(both) == totals['n']
assert [sum(r['tokens'] for r in a) for a in zip(*both)] == [totals['native_tokens'], totals['other_tokens']]
print('native first key differs', totals['have_first'] - totals['same_key'])
print('opening', Counter(x['state'] for x in rows))
print('ties', sum(x['parent']['score'] == x['child']['score'] for x in rows))
print('different scores', [(x['task'], x['state'], x['context']['uncertainty']) for x in rows
                           if x['parent']['score'] != x['child']['score']])
for rule in policy['rules']:
    matches = [r for r in rows if r['domain'] == rule['domain'] and r['state'] == rule['state']
               and all(r['context'][k] == v for k, v in rule['when'].items())]
    stats = next(c['stats'] for c in policy['audit']['candidates'] if all(c[k] == v for k, v in rule.items()))
    print('G2', rule, 'covered', len(matches), 'wins/losses', stats['wins'], stats['losses'])
for source in ('all', 'fresh'):
    paired('G2 ' + source, [(r['control'], r['candidate']) for r in snap['g2']
                           if r['status'] == 'scored' and source in ('all', r['source'])])

hit = {(x['task'], x['arm']): sorted((h for h in x['hits'] if h['kind'] != 'fresh'),
       key=lambda h: int(h['anchor'][1:])) for x in screen}
for d in ('appworld', 'swegym'):
    single, first, any_risk, two = [], Counter(), 0, 0
    for r in rows:
        if r['domain'] != d:
            continue
        active = [a for a in ('parent', 'child') if hit[r['task'], a]]
        for a in active:
            first[hit[r['task'], a][0]['kind']] += 1
        any_risk += bool(active)
        two += len(active) == 2
        if len(active) == 1:
            other = 'child' if active[0] == 'parent' else 'parent'
            single.append((r[other], r[active[0]]))
    print(d, 'first', first, 'any/both', any_risk, two)
    paired(d + ' no risk vs risk (descriptive)', single)
    print('higher cost on risk side', sum(b['tokens'] > a['tokens'] for a, b in single))

initial = fit_review(rows, screen)['rules']
groups = {r['group'] for r in rows}
print('same enabled rules by group', sum(fit_review(rows, screen, exclude=g)['rules'] == initial
                                       for g in groups), '/', len(groups))
print('snapshots', len(snap['rules']), 'same rules', all(v == initial for v in snap['rules'].values()))
first = [r for r in snap['runs'] if r['experiment'] == 'delta-r61-20261216' and r['split'] == 'train']
assert all(r['status'] == 'scored' and not r['trace']['requested'] for r in first)
paired('R61 untriggered training', [(r['control'], r['candidate']) for r in first])
for r in snap['runs']:
    if r['trace']['requested']:
        a = r['alignment']
        print(r['task'], 'first different command', a['first_different_command'],
              'review', r['trace']['anchor'], r['trace']['action'], r['trace']['signal'], r['status'])
print('returned models', Counter({k: sum(v['count'] for r in snap['runs'] for v in r['versions']
                                        if v['returned_model'] == k)
                                  for k in {v['returned_model'] for r in snap['runs'] for v in r['versions']}}))
