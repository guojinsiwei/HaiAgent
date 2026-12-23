"""Read the five pinned arms, using only the designated ungraded R5.1 retry."""
from collections import Counter
import json
from metrics import _summary
from prepare_r52 import DELTA, EXPERIMENT, PARENT, ROOT, digest, read, sha

R5 = PARENT.parent/'swev-delta-r5-20261215'
R51 = PARENT.parent/'swev-delta-r51-20261215'
RETRY = PARENT.parent/'swev-delta-r51-7080-20261215'
TASK = 'pylint-dev__pylint-7080'
R5_EID = 'ded2758f4a79a3c3631e8f504bf47da3aed2bf58c340d10d8011108c7510d5b7'
R5_SRC = '4e7301367a56077ac6e582c487d2195702e47a6251c28871eb954cb84651a72d'
R51_EID = 'cf948b2cf2180056c1b6ab532b3fe42c6950f915ca3da5b2fb65e2e672ba2f10'
RETRY_EID = 'edc554633d0e4a1bdddf8f36dbb28c7478f4fc7e5764d2323e9eaf0917f63e1a'
R51_SRC = '398c0d16a84a232739d6fdb31d6f0c918482d2d99d1795c560dde3a4dcdccff6'
R43_SRC = 'b96aafad045c2c2ae5173e6f2e78eba7503620e9c24b4d0e3f51e58d292a3f64'
CONFIG = ('benchmark', 'revision', 'worker', 'model', 'endpoint', 'peer', 'reasoning',
          'fallback', 'limit', 'per_arm', 'grader_slots', 'api_slots', 'attempt_limit')


def snapshot(folder, eid, sources):
    protocol = read(folder/'protocol.json')
    if protocol.pop('experiment') != eid or digest(protocol) != eid or protocol['arms'] != sources:
        raise ValueError('protocol mismatch: ' + folder.name)
    transport = protocol['hashes'].get('pair-stream.mjs')
    if transport and sha(folder/'pair-stream.mjs') != transport:
        raise ValueError('stream drift: ' + folder.name)
    data = read(folder/'summary.json')
    rows = {k: {} for k in sources}
    tasks = {r['task'] for r in protocol['jobs']}
    for row in data['rows']:
        arm, task = row['arm'], row['task']
        if task not in tasks or task in rows[arm]:
            raise ValueError('unknown or duplicate task')
        if row['score'] is not None:
            audit = folder/'runs'/task/arm/'audit'
            official = read(audit/'official.json')
            if (row['phase'] != 'scored' or row['experiment'] != eid or row['source'] != sources[arm]
                    or row['score'] not in (0,1) or row['score'] != official['score']
                    or official['id'] != task or
                    (transport and read(audit/'pair-identity.json').get('stream') != transport)):
                raise ValueError('unbound official result: ' + task)
        rows[arm][task] = row
    return protocol, rows


def merge_retry(original, protocol, stream_hash):
    old = original[TASK]
    info = dict(task=TASK, merged=False, original_phase=old['phase'], original_tokens=old['tokens'])
    if not (RETRY/'summary.json').exists():
        return info
    if old['score'] is not None or old['phase'] != 'interrupted' or old['experiment'] != R51_EID:
        raise ValueError('only the original ungraded interruption can be retried')
    retry, rows = snapshot(RETRY, RETRY_EID, {'delta':R51_SRC})
    if (retry['retry_of'] != R51_EID or retry['hashes'].get('pair-stream.mjs') != stream_hash
            or retry['jobs'] != [j for j in protocol['jobs'] if j['task']==TASK]
            or any(protocol[k] != retry[k] for k in (*CONFIG, 'slots', 'generation',
                                                      'online_learning', 'route_policy_sha256'))):
        raise ValueError('retry protocol drift')
    info['experiment'] = RETRY_EID
    row = rows['delta'].get(TASK)
    if row:
        info.update(phase=row['phase'], score=row['score'], retry_tokens=row['tokens'],
                    original_plus_retry=_summary([old, row]))
        if row['score'] is not None:
            original[TASK] = row
            info['merged'] = True
    return info


def events(folder, task):
    [log] = (folder/'runs'/task/'delta'/'audit'/'kz').glob('*.jsonl')
    counts = Counter()
    selected = set()
    with log.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            e = json.loads(line)
            prefix, _, tag = e['event'].partition('_')
            if prefix not in ('r5','r51','r52'):
                continue
            counts[tag] += 1
            if tag == 'span_observation' and e.get('changed'):
                counts['span_changed'] += 1
            if tag == 'probe_injected':
                counts['injected_' + e['action']] += 1
                if e.get('credit') is not None:
                    counts['injected_with_credit'] += 1
            if tag in ('feedback', 'policy_update', 'review_requested', 'review_advanced'):
                counts[f"{tag}_{e.get('reason')}"] += 1
            if tag == 'recommendation':
                counts['recommended_' + e['action']] += 1
            if tag in ('selection','executed') and e.get('adopted'):
                key = (e['session'], e['revision'])
                if tag == 'selection':
                    selected.add(key)
                elif key not in selected:
                    raise ValueError('unbound adoption: ' + task)
                counts['adopted_' + tag] += 1
    return counts


def compare():
    base, old = snapshot(PARENT, EXPERIMENT, dict(delta=DELTA, r43=R43_SRC))
    r5, previous = snapshot(R5, R5_EID, dict(delta=R5_SRC))
    r51, latest = snapshot(R51, R51_EID, dict(delta=R51_SRC))
    pin = read(ROOT/'r52.json')
    eid = read(ROOT/'protocol.json')['experiment']
    new, current = snapshot(ROOT, eid, dict(delta=pin['source']))
    if (new['generation'] != 'R5.2' or new['online_learning'] != 'per_task_only'
            or new['route_policy_sha256'] != pin['route_policy_sha256']
            or sha(ROOT/'r52.json') != new['hashes']['r52.json']
            or new['slots'] != r5['slots'] or new['slots'] != r51['slots']
            or new['parent'] != EXPERIMENT or len(new['jobs']) != 12):
        raise ValueError('invalid candidate')
    for k in ('jobs', *CONFIG):
        if not base[k] == r5[k] == r51[k] == new[k]:
            raise ValueError('config drift: ' + k)
    retry = merge_retry(latest['delta'], r51, new['hashes']['pair-stream.mjs'])
    arms = {**old, 'r5':previous['delta'], 'r51':latest['delta'], 'r52':current['delta']}
    tasks = [r['task'] for r in new['jobs']]

    def paired(names):
        return [t for t in tasks if all(arms[k].get(t,{}).get('score') in (0,1) for k in names)]

    def stats(names, ids):
        return {k:_summary([arms[k][t] for t in ids if t in arms[k]]) for k in names}

    shared = paired(arms)
    joint = [t for t in shared if all(rows[t]['score'] for rows in arms.values())]
    out = dict(experiments=[EXPERIMENT, R5_EID, R51_EID, eid], r51_retry=retry,
               arms=stats(arms,tasks), paired_tasks=shared, paired=stats(arms,shared),
               joint_tasks=joint, joint=stats(arms,joint), versus={}, policy={})
    for name, folder in [('r5',R5), ('r51',R51), ('r52',ROOT)]:
        logs = {t:events(RETRY if name=='r51' and t==TASK and retry['merged'] else folder, t)
                for t in paired([name])}
        out['policy'][name] = dict(paired=sum((logs[t] for t in shared), Counter()),
                                   scored=sum(logs.values(), Counter()), scored_tasks=logs)
    for k in ('delta','r43','r5','r51'):
        a, b = arms[k], arms['r52']
        names = (k,'r52')
        ids = paired(names)
        both = [t for t in ids if a[t]['score'] and b[t]['score']]
        out['versus'][k] = dict(paired_tasks=ids, paired=stats(names,ids),
            joint_tasks=both, joint=stats(names,both),
            only_reference=[t for t in ids if a[t]['score'] > b[t]['score']],
            only_r52=[t for t in ids if a[t]['score'] < b[t]['score']])
    return out


if __name__ == '__main__':
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
