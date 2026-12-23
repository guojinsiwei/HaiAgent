"""Read the four pinned arms. No solver calls and no grade changes."""
from collections import Counter
import json
from metrics import _summary
from prepare_r51 import DELTA, EXPERIMENT, PARENT, ROOT, digest, read, sha

R5 = PARENT.parent/'swev-delta-r5-20261215'
R5_EID = 'ded2758f4a79a3c3631e8f504bf47da3aed2bf58c340d10d8011108c7510d5b7'
R5_SRC = '4e7301367a56077ac6e582c487d2195702e47a6251c28871eb954cb84651a72d'
R43_SRC = 'b96aafad045c2c2ae5173e6f2e78eba7503620e9c24b4d0e3f51e58d292a3f64'
CONFIG = ('jobs','benchmark','revision','worker','model','endpoint','peer','reasoning',
          'fallback','limit','per_arm','grader_slots','api_slots','attempt_limit')


def events(task):
    [log] = (ROOT/'runs'/task/'delta'/'audit'/'kz').glob('*.jsonl')
    counts = Counter()
    adopted, executed = set(), set()
    with log.open('rb') as stream:
        for line in stream:
            if not line.strip():
                continue
            e = json.loads(line)
            tag = e.get('event')
            if tag == 'r51_opportunity':
                counts['opportunities'] += 1
                for k in ('state','decision','reason'):
                    counts[f'opportunity_{k}_{e.get(k)}'] += 1
            elif tag == 'r51_feedback':
                counts['feedback'] += 1
                counts[f"feedback_reward_{e.get('reward')}"] += 1
                counts[f"feedback_reason_{e.get('reason')}"] += 1
            elif tag == 'r51_review_requested':
                counts['review_requested'] += 1
                counts[f"requested_{e.get('reason')}"] += 1
            elif tag == 'r5_review_advanced':
                counts['review_advanced'] += 1
            elif tag == 'r5_policy_update':
                counts['updates'] += 1
                counts[f"update_{e['action']}_{e['reward']}"] += 1
            elif tag == 'r5_recommendation':
                counts['recommendations'] += 1
                counts['recommend_' + e['action']] += 1
            elif tag in ('r5_selection','r5_executed'):
                key = (e['session'], e['revision'])
                if tag == 'r5_selection':
                    counts['selections'] += 1
                    if e['adopted']:
                        adopted.add(key)
                else:
                    counts['executions'] += 1
                    if e['adopted']:
                        if key not in adopted:
                            raise ValueError('unbound R5.1 adoption: '+task)
                        executed.add(key)
    counts.update(adopted=len(adopted), adopted_executed=len(executed))
    return counts


def snapshot(folder, eid, sources):
    protocol = read(folder/'protocol.json')
    if protocol.pop('experiment') != eid or digest(protocol) != eid or protocol['arms'] != sources:
        raise ValueError(f'protocol mismatch: {folder.name}')
    data = read(folder/'summary.json')
    rows = {k:{} for k in sources}
    tasks = {r['task'] for r in protocol['jobs']}
    for r in data['rows']:
        arm, t = r['arm'], r['task']
        if t not in tasks or t in rows[arm]:
            raise ValueError('unknown or duplicate task')
        if r['score'] is not None and (r['phase']!='scored' or r['source']!=sources[arm]
                                       or r['experiment']!=eid or r['score'] not in (0,1)):
            raise ValueError('unbound official result')
        rows[arm][t] = r
    return protocol, data['at'], rows


def compare():
    base,t0,old = snapshot(PARENT,EXPERIMENT,dict(delta=DELTA,r43=R43_SRC))
    r5,t5,previous = snapshot(R5,R5_EID,dict(delta=R5_SRC))
    pin = read(ROOT/'r51.json')
    eid = read(ROOT/'protocol.json')['experiment']
    new,t1,current = snapshot(ROOT,eid,dict(delta=pin['source']))
    if (new['generation']!='R5.1' or new['online_learning']!='per_task_only'
            or new['route_policy_sha256']!=pin['route_policy_sha256']
            or sha(ROOT/'r51.json')!=new['hashes']['r51.json'] or new['slots']!=r5['slots']
            or new['parent']!=EXPERIMENT or len(new['jobs'])!=12):
        raise ValueError('invalid candidate')
    for k in CONFIG:
        if not base[k]==r5[k]==new[k]:
            raise ValueError('config drift: '+k)
    arms = {**old, 'r5':previous['delta'], 'r51':current['delta']}
    tasks = [r['task'] for r in new['jobs']]
    paired = [t for t in tasks if all(rows.get(t,{}).get('score') in (0,1) for rows in arms.values())]
    joint = [t for t in paired if all(rows[t]['score'] for rows in arms.values())]
    def stats(names, ids):
        return {k:_summary([arms[k][t] for t in ids if t in arms[k]]) for k in names}
    logs = {t:events(t) for t in paired}
    totals = Counter()
    for row in logs.values():
        totals.update(row)
    out = dict(snapshots=[t0,t5,t1],experiments=[EXPERIMENT,R5_EID,eid],
               paired_tasks=paired,joint_tasks=joint,r51_policy=dict(paired=totals,scored_tasks=logs),
               arms=stats(arms,tasks),paired=stats(arms,paired),joint=stats(arms,joint),versus={})
    for k in ('delta','r43','r5'):
        a,b = arms[k],arms['r51']
        both = [t for t in paired if a[t]['score'] and b[t]['score']]
        out['versus'][k] = dict(joint_tasks=both,joint=stats((k,'r51'),both),
            only_reference=[t for t in paired if a[t]['score']>b[t]['score']],
            only_r51=[t for t in paired if a[t]['score']<b[t]['score']])
    return out


if __name__=='__main__':
    print(json.dumps(compare(),ensure_ascii=False,indent=2))
