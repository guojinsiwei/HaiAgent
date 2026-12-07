"""Read the existing eight-task campaign and keep a local, shareable progress receipt."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
import subprocess

REQUIRED = {'plugin.mjs', 'full-task.mjs', 'outcome-recovery.mjs', 'public-contract.mjs', 'full-integration.mjs'}


def read(path):
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return {}


def utc(stamp):
    return datetime.fromisoformat(stamp.replace('Z', '+00:00'))


def progress(root):
    health = read(root / 'health.json')
    lock = read(root / 'algorithm-source-lock.json').get('sources', {})
    now = datetime.now(timezone.utc)
    rows = []
    bounds = []
    for job in health.get('rows', []):
        live_dirs = list((root / 'jobs' / job['job']).glob('*/agent/live'))
        row = dict(task=job['task'], state=job['state'], preflight=job.get('preflight_ok', False),
                   sources_verified=False, completed_responses=0, tools=0, official_reward=None)
        rows.append(row)
        if len(live_dirs) != 1:
            continue
        live = live_dirs[0]
        proof = read(live / 'loaded-candidate.json').get('loaded', {})
        row['sources_verified'] = set(proof) == REQUIRED and all(lock.get(k) == v for k, v in proof.items())
        usage = read(live / 'shared-state.json')
        row.update(requests=usage.get('requests', 0), tools=usage.get('tools', 0),
                   total_tokens_including_cache=sum(usage.get(k, 0) for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')),
                   unknown_usage=usage.get('unknownUsageRequests'))
        trial = read(live.parent.parent / 'result.json')
        row['official_reward'] = ((trial.get('verifier_result') or {}).get('rewards') or {}).get('reward')
        row['solver_exited'] = bool(read(live / 'agent-exit.json'))
        try:
            with (live / 'shared.jsonl').open() as fp:
                first = last = None
                for line in fp:
                    try:
                        e = json.loads(line)
                        ts = utc(e['time'])
                    except (KeyError, ValueError):
                        continue
                    if e.get('event') == 'request_end' and e.get('completed') is True:
                        row['completed_responses'] += 1
                        first = min(first, ts) if first else ts
                    if e.get('event') in ('request_end','request','tool'):
                        last = max(last, ts) if last else ts
        except OSError:
            continue
        if first and last and row['sources_verified']:
            row.update(first_response_utc=first.isoformat(), last_execution_event_utc=last.isoformat())
            bounds.append((first,last))
    target = len(set(r['task'] for r in rows)) == len(rows) == len(bounds) == 8
    start = max((a for a,b in bounds), default=None)
    end = min((b for a,b in bounds), default=None)
    overlap = target and end > start
    return dict(checked_utc=now.isoformat(), state=health.get('state','awaiting_health'),
                health_updated_utc=health.get('updated_utc'), rows=rows,
                verified_eight_solver_overlap=overlap,
                overlap_interval_utc=[start.isoformat(),end.isoformat()] if overlap else None,
                overlap_seconds_lower_bound=(end-start).total_seconds() if overlap else 0,
                measurement='Intersection from first completed paid model response through last observed request, response, or tool event for each distinct verified solver.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fixture', type=Path)
    parser.add_argument('--output', type=Path, default=Path(__file__).with_name('tb2-critic8-status.json'))
    args = parser.parse_args()
    if args.fixture:
        print(json.dumps(progress(args.fixture)))
        return
    # The remote fragment reads one fixed campaign and emits only whitelisted fields.
    source = Path(__file__).read_text(encoding='utf-8').split('def main():', 1)[0]
    source += "\nprint(json.dumps(progress(Path('/mnt/sdb/home/lizh639/tb2-hld-v7-critic8-20261202'))))\n"
    cmd = ['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-o','StrictHostKeyChecking=yes',
           '-i',str(Path.home()/'.ssh/cubestudio_notebook'),'lizh639@172.16.108.236','python3','-']
    raw = subprocess.run(cmd, input=source, text=True, check=True, capture_output=True, timeout=60)
    report = json.loads(raw.stdout)
    temp = args.output.with_suffix('.tmp')
    temp.write_text(json.dumps(report, indent=2)+'\n', encoding='utf-8')
    temp.replace(args.output)
    print(json.dumps(report))


if __name__ == '__main__':
    main()
