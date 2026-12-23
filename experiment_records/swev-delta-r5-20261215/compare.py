"""Read both summary snapshots. Compare frozen Delta and R5 on official pairs."""
import json
from collections import Counter
from prepare_r5 import PARENT, ROOT, EXPERIMENT, DELTA, digest, read
from metrics import _summary


def policy_events(task):
    files = list((ROOT/'runs'/task/'delta'/'audit'/'kz').glob('*.jsonl'))
    if len(files) != 1:
        raise ValueError('expected one R5 journal: ' + task)
    count = Counter()
    adopted, executed = set(), set()
    with files[0].open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            event = json.loads(line)
            kind = event.get('event')
            if kind == 'r5_review_advanced':
                count['review_advanced'] += 1
            elif kind == 'r5_policy_update':
                count['updates'] += 1
                outcome = {1: 'positive', -1: 'negative'}[event['reward']]
                count['update_' + event['action'] + '_' + outcome] += 1
            elif kind == 'r5_recommendation':
                count['recommendations'] += 1
                count['recommend_' + event['action']] += 1
            elif kind in ('r5_selection', 'r5_executed'):
                key = (event['session'], event['revision'])
                if kind == 'r5_selection':
                    count['selections'] += 1
                    if event['adopted']:
                        adopted.add(key)
                elif event['adopted']:
                    if key not in adopted:
                        raise ValueError('unbound R5 action: ' + task)
                    executed.add(key)
    count['adopted'] = len(adopted)
    count['adopted_executed'] = len(executed)
    return count


def snapshot(folder, expected, source):
    protocol = read(folder/'protocol.json')
    actual = protocol.pop('experiment')
    if (actual != digest(protocol) or expected != actual or
            protocol['arms']['delta'] != source):
        raise ValueError('protocol mismatch')
    data = read(folder/'summary.json')
    rows = {}
    for r in data['rows']:
        if r['arm'] != 'delta':
            continue
        if r['task'] in rows:
            raise ValueError('duplicate task')
        if r['score'] is not None and (r['phase'] != 'scored' or r['source'] != source
                                       or r['experiment'] != actual):
            raise ValueError('unbound result')
        rows[r['task']] = r
    return protocol, data['at'], rows


def compare():
    eid = read(ROOT/'protocol.json')['experiment']
    if eid == EXPERIMENT:
        raise ValueError('same experiment')
    original, t0, a = snapshot(PARENT, EXPERIMENT, DELTA)
    pin = read(ROOT/'r5.json')
    new, t1, b = snapshot(ROOT, eid, pin['source'])
    if new['online_learning'] != 'per_task_only' or new['route_policy_sha256'] != pin['route_policy_sha256']:
        raise ValueError('unexpected R5 learning protocol')
    for field in ('jobs', 'revision', 'worker', 'model', 'endpoint', 'peer', 'reasoning',
                  'fallback', 'limit', 'per_arm', 'grader_slots', 'api_slots', 'attempt_limit'):
        if original[field] != new[field]:
            raise ValueError('config drift: ' + field)
    if new['parent'] != EXPERIMENT or new['slots'] != 4:
        raise ValueError('unexpected R5 schedule')
    tasks = [r['task'] for r in new['jobs']]
    paired = [t for t in tasks if all(x.get(t, {}).get('score') in (0, 1) for x in (a, b))]
    joint = [t for t in paired if a[t]['score'] and b[t]['score']]
    output = dict(snapshots=[t0, t1], experiments=[EXPERIMENT, eid], paired_tasks=paired,
                  joint_tasks=joint, only_delta=[t for t in paired if a[t]['score'] > b[t]['score']],
                  only_r5=[t for t in paired if a[t]['score'] < b[t]['score']])
    events = {t: policy_events(t) for t in tasks if b.get(t, {}).get('score') in (0, 1)}
    output['r5_policy'] = dict(online_learning=new['online_learning'],
                               route_policy_sha256=new['route_policy_sha256'], scored_tasks=events)
    for key, subset in [('arms', tasks), ('paired', paired), ('joint', joint)]:
        output[key] = {label: _summary([arm[t] for t in subset if t in arm])
                       for label, arm in [('delta', a), ('r5', b)]}
        counts = Counter()
        for task in subset:
            if task in events:
                counts.update(events[task])
        output['r5_policy'][key] = counts
    return output


if __name__ == '__main__':
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
