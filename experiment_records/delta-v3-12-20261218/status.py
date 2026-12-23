"""Local read-only TB2 triad report. Python 3.8+, no network, no model calls."""
import argparse
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path


ROOT = Path('/mnt/data3/surf3/tb2-delta-v3-12-20261218')
ARMS = ('delta', 'v2', 'v3')
IDENTITY = ('returned_model', 'model_version', 'model_snapshot', 'system_fingerprint')
TZ = timezone(timedelta(hours=8))


def read(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


def label(value):
    if value is None:
        return None
    s = str(value)
    if re.fullmatch(r'[A-Za-z0-9_.:+/-]{1,100}', s) and not re.search(r'(?i)sk-|rk-|bearer', s):
        return s
    return 'unstructured'


def journal(path, wanted=None):
    if path.is_file() and not path.is_symlink():
        with path.open('rb') as stream:
            for line in stream:
                if line.endswith(b'\n') and line.strip() and (not wanted or any(k in line for k in wanted)):
                    yield json.loads(line)


def supervisor_alive(identity):
    try:
        stat = Path('/proc', str(int(identity['pid'])), 'stat').read_text().rsplit(')', 1)[1].split()
        return (stat[0] != 'Z' and stat[19] == str(identity['start'])
                and Path('/proc/sys/kernel/random/boot_id').read_text().strip() == identity['boot'])
    except (OSError, KeyError, TypeError, ValueError, IndexError):
        return False


def inspect(root, row, plan, lock, proto, versions):
    arm, task = row['arm'], row['task']
    state = row['state']
    item = dict(task=task, arm=arm, state=label(state), valid=False, preflight=row.get('preflight_ok'),
                requests=0, settled=0, tokens=0, identities=0, roles=Counter(), role_tokens=Counter(),
                diagnosis=Counter(), triggers=Counter(), origins=Counter(), http=Counter(), issues=[])
    result = row.get('result') or {}
    if state == 'engineering_failure':
        item['failure'] = label(result.get('reason') or result.get('exception_type') or 'engineering_failure')
    dirs = list((root/'jobs'/row['job']).glob('*/agent/live'))
    if len(dirs) != 1:
        if state == 'done' or len(dirs) > 1:
            item['issues'].append('missing_or_ambiguous_trial')
        return item
    live = dirs[0]
    proof = read(live/'loaded-candidate.json')
    pin = read(live/'monitor-ablation.json')
    policy = plan['policies'][arm]
    source = plan['sources'][arm]
    actual = {k: lock['sources'][k] for k in lock['modules']}
    item['loaded'] = bool(actual and proof.get('method') == lock['method'] and proof.get('loaded') == actual)
    bound = dict(arm='monitor-on' if arm == 'delta' else 'monitor-off', trialArm=arm,
                 task=task, validation=plan['validation'], policy=policy, sourceHash=source,
                 monitorEnabled=arm == 'delta', advisorEnabled=arm != 'v3',
                 plannerEnabled=True, plannerProtocol=3, criticEnabled=True)
    item['bound'] = all(k in pin and pin[k] == v for k, v in bound.items())
    log = live/'provider-events.jsonl'
    req, ids, paid = {}, {}, {}
    try:
        for e in journal(log):
            kind, key = e.get('event'), e.get('lease')
            if kind == 'request':
                req[key] = role = label(e.get('role'))
                item['requests'] += 1
                item['roles'][role or 'unknown'] += 1
                if e.get('endpoint') != proto['endpoint'] or e.get('requested_model') != proto['model']:
                    item['issues'].append('route_mismatch')
                if (arm != 'delta' and role == 'monitor') or (arm == 'v3' and role in ('advisor','diagnostic_advisor','supervisor')):
                    item['issues'].append('disabled_role_called')
            elif kind == 'response_headers':
                item['http'][str(e.get('status'))] += 1
            elif kind == 'llm_identity':
                ids[key] = tuple(label(e.get(k)) for k in IDENTITY)
                item['identities'] += 1
            elif kind == 'settlement_accepted':
                paid[key] = e['tokens']
                item['settled'] += 1
        for key, identity in ids.items():
            versions[(arm, req.get(key) or 'unknown') + identity] += 1
        for key, tokens in paid.items():
            item['tokens'] += tokens
            item['role_tokens'][req.get(key) or 'unknown'] += tokens
        if log.is_file():
            item['last_event_s'] = round(time.time()-log.stat().st_mtime)
        checks = []
        for path in (live/'kz').glob('*.jsonl'):
            for e in journal(path, (b'delta_review_policy_loaded', b'planner_diagnosis')):
                if e.get('event') == 'delta_review_policy_loaded':
                    checks.append(e.get('sourceHash') == source and e.get('policy') == policy
                                  and e.get('taskId') == task and e.get('validationId') == plan['validation'])
                if e.get('event') == 'planner_diagnosis':
                    item['diagnosis'][label(e.get('verdict')) or 'unknown'] += 1
                    item['origins'][label(e.get('origin')) or 'unknown'] += 1
                    trigger = e.get('trigger')
                    if isinstance(trigger, dict):
                        trigger = trigger.get('kind')
                    item['triggers'][label(trigger) or 'unknown'] += 1
        item['policy_ok'] = not checks if arm == 'delta' else bool(checks) and all(checks)
    except (OSError, ValueError, TypeError, KeyError):
        item['issues'].append('log_incomplete')
    stop = live/'provider-stop.json'
    if stop.exists():
        item['stop'] = label(read(stop).get('kind')) or 'provider_stop'
        item['issues'].append('provider_stop')
    if state == 'done':
        trial = read(live.parent.parent/'result.json')
        score = ((trial.get('verifier_result') or {}).get('rewards') or {}).get('reward')
        item['score'] = score if type(score) in (int, float) and score in (0, 1) else None
        item['checksum'] = trial.get('task_checksum')
        complete = (len(req) == item['requests'] == item['settled'] == item['identities'] > 0
                    and req.keys() == ids.keys() == paid.keys() and None not in req)
        for k, ok in [('official', item['score'] is not None and item['score'] == result.get('reward')
                       and trial.get('task_name') == task and bool(item['checksum'])),
                      ('engineering', row.get('engineering_clean')), ('accounting', complete),
                      ('binding', item['bound']), ('source', item['loaded']), ('policy', item.get('policy_ok'))]:
            if not ok:
                item['issues'].append(k)
        item['valid'] = not item['issues']
    item['issues'] = sorted(set(item['issues']))
    return item


def report(root=ROOT, details=False):
    plan = read(root/'timing-plan.json')
    progress = read(root/'admissions.json')
    proto = read(root/'protocol.json')
    health = progress or read(root/'health.json')
    now = datetime.now(TZ)
    out = dict(time=now.isoformat(timespec='seconds'), state=label(health.get('state')) or 'not_started',
               supervisor_alive=supervisor_alive(health.get('supervisor_identity') or {}),
               auth_paused=bool(health.get('auth_paused')), hold=(root/'PAID_START_HOLD').exists(),
               halt_reason=label((health.get('spending') or {}).get('halt_reason')))
    if health.get('updated_utc'):
        out['heartbeat_s'] = round((now-datetime.fromisoformat(health['updated_utc'].replace('Z','+00:00'))).total_seconds())
    if not plan:
        return out
    rows = progress.get('rows') or read(root/'claimed-pending.json').get('rows', [])
    locks = read(root/'algorithm-source-lock.json').get('arms', {})
    tasks = plan['tasks']
    keys = {(t, a) for t in tasks for a in ARMS}
    if (len(keys) != 36 or len(rows) != 36 or {(r['task'],r['arm']) for r in rows} != keys or
            len({r['job'] for r in rows}) != 36 or set(plan['sources']) != set(ARMS) or
            not all(re.fullmatch(r'[a-zA-Z0-9_.-]+', r['job']) and r['job'] not in ('.','..') for r in rows)):
        raise ValueError('unexpected registered roster')
    for arm in ARMS:
        src = locks[arm]['sources']
        digests = [hashlib.sha256(json.dumps(v, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                   for v in (src, sorted(src.items()))]
        if plan['sources'][arm] not in digests:
            raise ValueError('mismatched arm source lock')
    versions = Counter()
    items = [inspect(root, r, plan, locks[r['arm']], proto, versions) for r in rows]
    ingress = read(root/'ingress-verified.json')
    out.update(model=label(proto['model']), endpoint=label(proto['endpoint']),
               ingress=dict(peer=label(ingress.get('peer')),fallback=ingress.get('fallback')),
               counts=Counter(r['state'] for r in items), arms={}, active=[], problems=[])
    for arm in ARMS:
        subset = [r for r in items if r['arm'] == arm]
        valid = [r for r in subset if r['valid']]
        ag = dict(states=Counter(r['state'] for r in subset), valid=len(valid),
                  passed=sum(int(r['score']) for r in valid), valid_tokens=sum(r['tokens'] for r in valid),
                  preflight_ok=sum(r['preflight'] is True for r in subset),
                  bound=sum(bool(r.get('bound')) for r in subset),loaded=sum(bool(r.get('loaded')) for r in subset))
        for k in ('requests','identities','settled','tokens'):
            ag[k] = sum(r[k] for r in subset)
        for k in ('roles','role_tokens','http','diagnosis','triggers','origins'):
            ag[k] = sum((r[k] for r in subset), Counter())
        out['arms'][arm] = ag
    for r in items:
        if r['state'] not in ('pending','engineering_failure','done','historical','paused_by_user'):
            out['active'].append(r)
        if r['state']=='engineering_failure' or r['issues']:
            out['problems'].append(r)
    out['versions'] = [dict(zip(('arm','role')+IDENTITY, values),count=n) for values,n in versions.items()]
    by_task = {(r['task'],r['arm']): r for r in items}
    matched, common = [], []
    for task in tasks:
        triplet = [by_task[task,a] for a in ARMS]
        if all(r['valid'] for r in triplet):
            if len({r['checksum'] for r in triplet}) != 1:
                out['problems'].append(dict(task=task,issues=['different_task_checksums']))
                continue
            matched.append(task)
            if all(r['score']==1 for r in triplet):
                common.append(task)
    def compare(names):
        return dict(count=len(names), passes={a:sum(int(by_task[t,a]['score']) for t in names) for a in ARMS},
                    tokens={a:sum(by_task[t,a]['tokens'] for t in names) for a in ARMS})
    out.update(paired=compare(matched), joint=compare(common),
               scores={t:{a:int(by_task[t,a]['score']) for a in ARMS} for t in matched})
    if details:
        out['rows'] = items
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--details', '--all', action='store_true')
    args = parser.parse_args()
    print(json.dumps(report(details=args.details), separators=(',',':')))
