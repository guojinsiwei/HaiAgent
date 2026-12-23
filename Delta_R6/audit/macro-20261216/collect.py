"""Read-only export, run with venv/bin/python -B - on surf3 from delta-r611-wave2-20261216.
Uses the deployment's own readers. No command text, model output or credentials are exported.
"""
from pathlib import Path
import json
from collections import Counter, defaultdict
from engine import read, lines, ROOT
P = ROOT.parent
by = defaultdict(list)
valid = []
for f in (P / 'delta-r52-train-20261215-r3p-fix').glob('runs/*/batch.json'):
    if read(f).get('phase') == 'validation':
        for k in f.parent.glob('*/outcome.json'):
            q = read(k)
            if q.get('status') == 'matched':
                valid.append({**q, 'path': str(k.parent.relative_to(P))})

def compare(r, split):
    a, b = (r[arm]['policy'][r['state']] for arm in ('parent', 'child'))
    order = ['parent', 'child'] if a == 'native' else ['child', 'parent'] if b == 'native' else None
    if order is None:
        return
    acts = []
    for side in order:
        p = P / r['path'] / side / 'audit' / 'kz'
        files = list(p.glob('*.jsonl'))
        assert len(files) == 1
        es = lines(files[0])
        ids = [i for i, e in enumerate(es) if e.get('event') == 'train_decision']
        assert len(ids) == 1
        i = ids[0]
        assert es[i]['action'] == r[side]['policy'][r['state']]
        rr = [e['evidence'] for e in es[i + 1:] if e.get('event') == 'outcome' and e['evidence'].get('executed') and e['evidence'].get('complete') and e['evidence'].get('key')]
        t = [(x.get('tool'), x.get('key')) for x in rr]
        acts.append((t, len([e for e in es[i + 1:] if e.get('event') == 'semantic_route_switched']), r[side]['score'], r[side]['tokens']))
    (u, s, sc, n), (v, t, tc, m) = acts
    q = dict(
        n=1,
        have_first=int(bool(u and v)),
        same_tool=int(bool(u and v and (u[0][0] == v[0][0]))),
        same_key=int(bool(u and v and (u[0] == v[0]))),
        same3=int(min(len(u), len(v)) >= 3 and u[:3] == v[:3]),
        neither_switched=int(s == t == 0),
        native_switched=int(s > 0),
        other_switched=int(t > 0),
        native_wins=int(sc > tc),
        other_wins=int(sc < tc),
        both=int(tc == sc == 1),
        native_score=sc,
        other_score=tc,
        native_tokens=n,
        other_tokens=m,
        common_n=n * tc * sc,
        common_m=m * tc * sc,
    )
    by[split + '/' + r['domain']].append(q)
    by[split].append(q)
    if sc != tc:
        by[split + '/discordant'].append(q)
for r in read('history-r6.json')['rows']:
    compare(r, 'train')
for r in valid:
    compare(r, 'validation')
actions = {k: dict(sum((Counter(q) for q in a), Counter())) for k, a in by.items()}
import datetime
from learn61 import trace

def journal(f):
    return [json.loads(s) for s in f.read_bytes().splitlines(keepends=True) if s.endswith(b'\n')] if f.is_file() else []

def reduced(x):
    return {k: x.get(k) for k in ['score', 'tokens']} if x else None
out = {'time': datetime.datetime.now(datetime.timezone.utc).astimezone().isoformat(), 'runs': [], 'rules': {}, 'g2': []}
for di in [P / 'delta-r61-20261216', P / 'delta-r611-20261216', ROOT]:
    results = {r['task']: r for f in di.glob('*results.json') for r in read(f)['rows']}
    for f in di.glob('review-*.json'):
        data = read(f)
        if 'model' in data:
            data = data['model']
        if 'rules' in data:
            out['rules'][di.name + '/' + f.name] = data['rules']
    for f in sorted(di.glob('runs/*/child/job.json')):
        j = read(f)
        a = f.parent / 'audit'
        es = journal(next((a / 'kz').glob('*.jsonl')))
        t = trace(es)
        r = results.get(j['task'], {})
        model = journal(a / 'provider-events.jsonl')
        resp = {e['lease']: e for e in model if e['event'] == 'llm_identity'}
        keys = ['endpoint', 'requested_model', 'returned_model', 'model_version', 'model_snapshot', 'system_fingerprint']
        models = Counter()
        for req in model:
            if req['event'] == 'request':
                resp_id = resp.get(req['lease'], {})
                models[tuple(((req if i < 2 else resp_id).get(k) for i, k in enumerate(keys)))] += 1
        anchor_cmp = None
        if t.get('requested'):
            folder = Path(r['path'])
            pair = read(folder / 'outcome.json')
            arm = r.get('control_arm') or next((a for a in ('parent', 'child') if (pair.get(a) or {}).get('policy', {}).get(pair.get('state')) == 'native'), 'parent')
            assert r['native']['tokens'] == pair[arm]['tokens'] and r['native']['score'] == pair[arm]['score']
            old = journal(next((folder / arm / 'audit' / 'kz').glob('*.jsonl')))

            def signature(events):
                at = next((i for i, x in enumerate(events) if x.get('event') == 'train_decision'))
                assert events[at]['action'] == 'native'
                return [x['evidence'] for x in events[at + 1:] if x['event'] == 'outcome' and int(x['evidence']['id'][1:]) <= int(t['anchor'][1:])]
            lhs, rhs = (signature(old), signature(es))

            def mismatch(keys):
                for l, h in zip(lhs, rhs):
                    if any((l.get(k) != h.get(k) for k in keys)):
                        return h['id']
                return rhs[len(lhs)]['id'] if len(lhs) < len(rhs) else None
            anchor_cmp = dict(
                control=arm,
                pre_review=len(rhs),
                first_different_tool=mismatch(['tool']),
                first_different_key=mismatch(['key']),
                first_different_command=mismatch(['tool', 'command']),
                first_receipt=rhs[0]['id'] if rhs else None,
            )
        out['runs'].append(dict(
            alignment=anchor_cmp,
            experiment=di.name,
            task=j['task'],
            split=j['split'],
            status=r.get('status', 'ongoing'),
            reason=str(r.get('reason', ''))[:51],
            control=reduced(r.get('native')),
            candidate=reduced(r.get('candidate')),
            trace=t,
            route_switches=sum((e.get('event') == 'semantic_route_switched' for e in es)),
            versions=[dict(zip(keys, k),
            count=v) for k, v in models.items()],
        ))
for r in read(P / 'delta-r6-g2-validation-20261216/results.json')['rows']:
    out['g2'].append(dict(
        task=r['task'],
        source=r.get('source'),
        status=r['status'],
        action=r.get('action'),
        control=reduced(r.get('native')),
        candidate=reduced(r.get('candidate')),
    ))
print(json.dumps(dict(actions=actions, **out)))
