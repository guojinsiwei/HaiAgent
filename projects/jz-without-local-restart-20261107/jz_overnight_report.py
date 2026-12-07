#!/usr/bin/env python3
"""Read-only progress snapshot for the JZ OSWorld CPU run."""

import argparse
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sqlite3


ROOT = Path('/data/share/lizh639/jz-live-validation-20261104/osworld-cpu-200-20261106')
ARMS = ('full', 'without_local', 'without_task', 'without_collaboration')
CHINA = timezone(timedelta(hours=8))
BUDGET_STOPS = ('all-role budget cannot reserve next request',
                'Shared experiment or cumulative task budget cannot reserve next request')


def read_json(path):
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def graph_status(arm):
    store = read_json(arm / 'registry' / 'experience-store.json')
    versions, history = store.get('versions', {}), store.get('history', [])
    active = store.get('active')

    def differs(parent, candidate):
        before = versions.get(parent, {}).get('workflow')
        after = versions.get(candidate, {}).get('workflow')
        return isinstance(before, dict) and isinstance(after, dict) and before != after

    candidates = [key for key, value in versions.items() if value.get('parent')]
    publications = [event for event in history if event.get('action') == 'promote']
    activation = next((event for event in reversed(history) if event.get('to') == active), {})
    return {
        'registered_candidates': len(candidates) if store else None,
        'graph_candidates': sum(differs(versions[key]['parent'], key) for key in candidates) if store else None,
        'graph_published': sum(differs(event.get('from'), event.get('to')) for event in publications) if store else None,
        'active_version': active,
        'active_since': activation.get('at'),
    }


def arm_status(arm):
    status = read_json(arm / 'status.json')
    scores = {}
    skipped = {row['index'] for row in status.get('skips', []) if isinstance(row, dict) and type(row.get('index')) is int}
    task_ids = set()
    ungraded = set()
    for path in sorted((arm / 'episodes').glob('*/result.json')):
        if not re.fullmatch(r'[0-9]+', path.parent.name):
            continue
        index = int(path.parent.name)
        if index < 1 or index in skipped:
            continue
        result = read_json(path)
        score = result.get('official_score')
        if any(marker in str(result.get(key, '')) for marker in BUDGET_STOPS
               for key in ('agent_status', 'error', 'task_end_reason')):
            ungraded.add(index)
            continue
        task_id = result.get('task_id')
        if (result.get('phase') == 'graded' and result.get('error', False) is None
                and not result.get('grading_error') and result.get('outcome_kind') != 'engineering_failure'
                and type(score) in (int, float) and math.isfinite(score) and task_id not in task_ids):
            scores.setdefault(index, score)
            if task_id:
                task_ids.add(task_id)
        else:
            ungraded.add(index)
    recorded = {row.get('index') for row in status.get('results', []) if type(row.get('index')) is int}
    return {
        'status': status.get('status'), 'recorded': len(recorded) if status else None,
        'completed': len(scores), 'successes': sum(score == 1 for score in scores.values()),
        'ungraded_results': len(ungraded - scores.keys()), 'skipped': len(skipped),
        'skip_reasons': dict(Counter(row.get('skip_kind', 'unspecified') for row in status.get('skips', []))),
        **graph_status(arm),
    }


def process_status(root):
    recovery, schedulers, evaluations = [], [], []
    workers = {arm: [] for arm in ARMS}
    evaluation_workers = {arm: [] for arm in ARMS}
    entry = str(root / 'runtime' / 'ablation' / 'online' / 'run.py')
    evaluator = str(root / 'runtime' / 'ablation' / 'online' / 'evaluate.mjs')
    recover = str(root / 'recover_boot.py')
    overnight_runner = str(root / 'overnight-20261107' / 'jz_overnight_runner.py')
    launchers = {str(root / name) for name in ('run_online.py', 'stream_runner.py')}
    for path in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = path.read_bytes().decode(errors='replace').rstrip('\0').split('\0')
        except OSError:
            continue
        pid = int(path.parent.name)
        if Path(args[0]).name.startswith('python'):
            if recover in args[1:4] or overnight_runner in args[1:4] and 'worker' not in args:
                recovery.append(pid)
            elif launchers.intersection(args[1:3]):
                schedulers.append(pid)
            elif 'worker' in args and (entry in args or overnight_runner in args) and len(args) > args.index('worker') + 3:
                out = Path(args[args.index('worker') + 3])
                if re.fullmatch(r'[0-9]+', out.name) and out.parent.parent.parent == root / 'arms':
                    arm = out.parent.parent.name
                    if out.parent.name == 'episodes' and arm in workers:
                        workers[arm].append(pid)
                for arm in ARMS:
                    if str(out).startswith(str(root / 'arms' / arm / 'updates') + '/'):
                        evaluation_workers[arm].append(pid)
        if len(args) >= 5 and args[1] == evaluator and args[-1] == str(root):
            evaluations.append(pid)
    return {'recovery_pids': sorted(recovery), 'scheduler_pids': sorted(schedulers),
            'workers': {arm: sorted(pids) for arm, pids in workers.items()},
            'evaluation_workers': {arm: sorted(pids) for arm, pids in evaluation_workers.items()},
            'evaluation_pids': sorted(evaluations)}


def budget_status(path, bucket):
    if not path:
        return None
    try:
        with closing(sqlite3.connect(Path(path).resolve().as_uri() + '?mode=ro', uri=True, timeout=5)) as db:
            db.execute('BEGIN')
            limits = dict(db.execute('SELECT name, amount FROM limits'))
            rows = db.execute('SELECT status, COUNT(*), SUM(charge) FROM calls WHERE bucket = ? GROUP BY status', (bucket,))
            totals = {status: {'calls': count, 'cny': charge or 0} for status, count, charge in rows}
    except sqlite3.Error:
        return None
    return {'bucket': bucket, 'total_limit': limits.get('total'), 'bucket_limit': limits.get(f'bucket:{bucket}'),
            **{status: totals.get(status, {'calls': 0, 'cny': 0}) for status in ('reserved', 'settled')}}


def skip_counts(events):
    if not events:
        return None
    try:
        with events.open(encoding='utf-8') as lines:
            return dict(Counter(match.group(1) for line in lines
                                if (match := re.search(r'\bSKIP[ \t]+([a-zA-Z0-9_.-]+)', line))))
    except OSError:
        return None


def render(report):
    arms, processes, budget = report['arms'], report['processes'], report['budget']
    print(f"# JZ OSWorld CPU 快照 · {report['time']}\n")
    print('| 实验组 | 状态 | 官方成功/完成 | 成功率 | 调度登记 | 跳过（另记） | 未计分结果 | 注册候选 | Graph 有差异 | Graph 已发布 | 任务进程 |')
    print('|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|')
    for arm, row in arms.items():
        rate = f"{row['successes']/row['completed']:.1%}" if row['completed'] else '—'
        activity = '解题中' if processes['workers'][arm] else ('验证中' if processes['evaluation_workers'][arm] else '未见解题/验证子进程')
        values = [arm, activity, f"{row['successes']}/{row['completed']}", rate, row['recorded'],
                  row['skipped'], row['ungraded_results'],
                  row['registered_candidates'], row['graph_candidates'], row['graph_published'], len(processes['workers'][arm])]
        print('| ' + ' | '.join(str(value) if value is not None else '未知' for value in values) + ' |')
    completed = sum(row['completed'] for row in arms.values())
    successes = sum(row['successes'] for row in arms.values())
    print(f'\n共 {completed} 项官方完成，其中 {successes} 项官方成功。')
    print(f"\n恢复进程 {len(processes['recovery_pids'])} 个，原调度进程 {len(processes['scheduler_pids'])} 个，独立评估进程 {len(processes['evaluation_pids'])} 个。")
    print(f"另有 {sum(len(pids) for pids in processes['evaluation_workers'].values())} 个验证任务进程。进程计数为采样瞬间值，学习提案和 VM 启动需结合日志判断。")
    if budget:
        reserved, settled = budget['reserved'], budget['settled']
        print(f"\n共享预算 `{budget['bucket']}`。已结算 ¥{settled['cny']:.4f}（{settled['calls']} 笔），"
              f"预留 ¥{reserved['cny']:.4f}（{reserved['calls']} 笔），总上限 ¥{budget['total_limit']}，分桶上限 ¥{budget['bucket_limit']}。")
    else:
        print('\n共享预算账本无法读取。')
    print('\n当前活跃版本与启用时间\n')
    for arm, row in arms.items():
        print(f"- `{arm}` · `{row['active_version'] or '未知'}` · {row['active_since'] or '未知'}")
    if report['skip_counts'] is not None:
        skips = '，'.join(f'{reason} {count} 次' for reason, count in sorted(report['skip_counts'].items()))
        print(f"\n维护跳过记录 · {skips or '0 次'}。")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--ledger', type=Path)
    parser.add_argument('--events', type=Path, help='Optional log with SKIP reason entries')
    parser.add_argument('--json', action='store_true')
    args = parser.parse_args()
    root = args.root.resolve()
    if not (root / 'arms').is_dir():
        parser.error('run root has no arms directory')
    budget = read_json(root / 'plan.json').get('shared_budget', {})
    report = {
        'time': datetime.now(CHINA).isoformat(timespec='seconds'),
        'arms': {arm: arm_status(root / 'arms' / arm) for arm in ARMS},
        'processes': process_status(root),
        'budget': budget_status(args.ledger or budget.get('path'), budget.get('bucket', 'osworld_ablation')),
        'skip_counts': skip_counts(args.events),
    }
    if args.json:
        print(json.dumps(report))
    else:
        render(report)


if __name__ == '__main__':
    main()
