"""Training-only aggregate diagnostics. The output only contains fixed labels and counts."""
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

SIGNALS = ('repeat', 'miss', 'failure', 'stalled', 'after_edit', 'rival', 'memory')
METRICS = ('evidence', 'failures', 'repeats', 'misses', 'public_passes', 'scope_changes')
EVENTS = ('evo_started', 'evo_committed', 'evo_skipped', 'evo_window_end',
          'budget_exhausted', 'fork9_selected')


def _check(condition, msg):
    if not condition:
        raise ValueError(msg)


def _read(path):
    return json.loads(path.read_bytes())


def _events(audit):
    job = audit.parent/'job.json'
    if job.exists():
        _check(_read(job)['split'] == 'train', 'only training jobs can supply feedback')
    journal, = (audit/'kz').glob('*.jsonl')
    with journal.open('rb') as log:
        for line in log:
            if line.strip():
                yield json.loads(line)


def _metrics(e):
    fail = (e.get('failureObserved') or e.get('nativeToolError') or e.get('timedOut')
            or e.get('checkStatus') == 'public_check_failed'
            or (not e.get('noMatch') and e.get('exitCode') not in (None, 0)))
    repeat = (e.get('repeatedObservationOf') or (e.get('repeatedObservationCount') or 0) > 1
              or ((e.get('identicalReceipt') or {}).get('count') or 0) > 1)
    changed = (str(e.get('before')).startswith('sha256:') and
               str(e.get('after')).startswith('sha256:') and e['before'] != e['after'])
    passed = e.get('complete') and not fail and e.get('checkStatus') == 'public_check_passed'
    return dict(evidence=1, failures=int(bool(fail)), repeats=int(bool(repeat)),
                misses=int(bool(e.get('noMatch'))), public_passes=int(bool(passed)),
                scope_changes=int(changed))


def summarize(audit: Path) -> dict:
    """Count follow-through once per commitment. Scope changes alone are not success."""
    names = (*METRICS, *EVENTS, 'incomplete', 'truncated', 'stalls', 'planner_failures',
             'route_switches', 'evo_switched', 'evo_followed', 'fork9_switched', 'fork9_followed',
             *('after_'+k for k in METRICS), *('signal_'+k for k in SIGNALS))
    counts = dict.fromkeys(names, 0)
    counts.update(window_actions=0, interrupted_windows=0)
    anchor = target = family = None
    for event in _events(Path(audit)):
        kind = event['event']
        if kind in EVENTS:
            counts[kind] += 1
        if kind == 'semantic_route_switched':
            counts['route_switches'] += 1
        if kind == 'evo_window_end':
            n = event.get('count', 0)
            if type(n) is int and n > 0:
                counts['window_actions'] += n
            counts['interrupted_windows'] += int(event.get('interrupted') is True)
        if kind == 'semantic_plan_failed':
            counts['planner_failures'] += 1
        if kind == 'monitor_review' and (event.get('review') or {}).get('verdict') == 'stalled':
            counts['stalls'] += 1
        if kind in ('semantic_planner_started', 'semantic_route_selected', 'semantic_route_switched',
                    'evo_started', 'evo_window_end'):
            target = family = None
        if kind == 'fork9_ready':
            anchor = event['view']['active']
            target = anchor if event['action'] == 'continue' else None
            family = None
        if kind in ('evo_committed', 'fork9_selected'):
            family = 'evo' if kind == 'evo_committed' else 'fork9'
            old, target = event.get('from', anchor), event['to']
            _check(isinstance(target, str) and target, 'missing chosen route')
            counts[family+'_switched'] += int(bool(old) and old != target)
            if family == 'evo':
                for s in SIGNALS:
                    counts['signal_'+s] += int(s in event['signals'])
        if kind != 'outcome':
            continue
        e = event.get('evidence')
        if not e or e.get('executed') is not True or e.get('jobStage') not in (None, 'final') or \
                str(e.get('callId')).startswith(('kz-critic-', 'kz-rollback-')):
            continue
        counts['incomplete'] += int(e.get('complete') is False)
        counts['truncated'] += int(bool(e.get('truncated') or e.get('truncatedByBytes')))
        metrics = _metrics(e)
        for k, value in metrics.items():
            counts[k] += value
        if target and e.get('semanticRoute') == target:
            if family:
                counts[family+'_followed'] += 1
                family = None
            for k, value in metrics.items():
                counts['after_'+k] += value
    counts['native_switches'] = max(0, counts['route_switches'] - counts['evo_switched']
                                    - counts['fork9_switched'])
    return counts


def history9(root: Path) -> list:
    """Recheck the common opening and official grades of each complete training triple."""
    root = Path(root)
    seen, jobs = set(), set()
    buckets = defaultdict(Counter)
    arms = {'control': 'continue', 'deepen': 'deepen', 'contrast': 'contrast'}
    for row in _read(root/'train9-triples.json'):
        _check(row['split'] == 'train' and row['task'] not in seen, 'unexpected split or duplicate')
        seen.add(row['task'])
        if not all(row[k]['status'] == 'scored' for k in arms):
            continue
        progress = row['features']['progress']
        _check(progress in ('unknown', 'blocked', 'advancing'), 'unknown progress class')
        for key, action in arms.items():
            arm = row[key]
            job = arm['job']
            _check(re.fullmatch('[0-9a-f]{20}', job) and job not in jobs and
                   arm['opening'] == row['opening'] and arm['action'] == action, 'unmatched branch')
            jobs.add(job)
            audit = root/'runs'/job/'child/audit'
            official = _read(audit/'official.json')
            score = official['score']
            _check(official['id'] == row['task'] and type(score) in (float, int) and
                   score in (0, 1) and score == arm['score'], 'unconfirmed official score')
            bucket = buckets[progress, action]
            bucket.update(summarize(audit))
            bucket.update(trials=1, passed=int(score), wins=int(score > row['control']['score']),
                          losses=int(score < row['control']['score']))
    return [dict(progress=progress, action=action, **{k: n for k, n in stats.items()
                 if n or k in ('passed', 'wins', 'losses', 'fork9_switched')})
            for (progress, action), stats in sorted(buckets.items())]
