"""Replay real, read-only journals locally. No raw text or receipts are written."""
import json
from pathlib import Path
import subprocess
import sys


def export_journals():
    # On the archive host, reuse the registered historical exporter and add
    # termination flags needed by v3/v4 without changing the old scripts.
    ROUTE_FIELDS.extend(['timedOut', 'aborted', 'suspect', 'noMatch'])
    counts = {Path(path).name: stream(Path(path), RouteDefinitions) for path in sys.argv[1:]}
    emit({'completeCampaigns': counts})
    sources = {
        'monitor12': 'c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf',
        'nomonitor-validation': '8253ffc155ac93f49f4eb5e8daf4687d6c2ae5ce7987e2b04df151706295c710',
    }
    kinds = {'outcome', 'background_job_evidence', 'semantic_route_action',
             'semantic_route_observation', 'semantic_route_selected', 'semantic_route_switched',
             'semantic_planner_unavailable', 'delta_review_check_observed'}
    for group, source in sources.items():
        root = Path('/mnt/data3/surf3') / ('tb2-delta2-' + group + '-20261213')
        plan = read(root / 'timing-plan.json')
        assert plan['sourceHash'] == source
        for job in read(root / 'health.json')['rows']:
            if job['arm'] == 'monitor-on':
                continue
            assert job['arm'] in {'monitor-off', 'fixed', 'evolved'}
            assert job['state'] in {'done', 'engineering_failure'}
            [live] = (root / 'jobs' / job['job']).glob('*/agent/live')
            pin = read(live / 'monitor-ablation.json')
            assert pin['task'] == job['task'] and pin['monitorEnabled'] is False
            [journal] = (live / 'kz').glob('*.jsonl')
            definitions = RouteDefinitions()
            digest = hashlib.sha256()
            events = []
            with journal.open('rb') as lines:
                for line in lines:
                    digest.update(line)
                    entry = json.loads(line)
                    definitions.inspect_event(entry)
                    if entry['event'] == 'delta_review_timing':
                        entry['routeDefinition'] = definitions.get(entry['routeId'])
                        events.append(entry)
                    elif entry['event'] in kinds:
                        item = {k: entry[k] for k in ('event', 'to', 'active', 'revision',
                                'route_id', 'routeId', 'callId', 'evidence_id', 'evidenceId', 'checks') if k in entry}
                        row = entry.get('evidence')
                        if isinstance(row, dict):
                            item['evidence'] = {k: row[k] for k in ROUTE_FIELDS if k in row}
                        events.append(item)
            emit(dict(campaign=root.name, sourceHash=source, arm=job['arm'], task=job['task'],
                      sha256=digest.hexdigest(), state=job['state'], policy=pin['policy'],
                      clean=job.get('engineering_clean') is True, events=events))


def replay():
    here = Path(__file__).resolve().parent
    out = here.parents[1] / 'experiment_records/tb2-delta2-v4-offline-20261213'
    legacy = [t for tag in ('result', 'additional')
              for t in json.loads((here / f'timing-replay-{tag}.json').read_bytes())['tasks']]
    campaigns = sorted({t['campaign'] for t in legacy})
    assert all(s.startswith('tb2-') and s.replace('-', '').isalnum() for s in campaigns)
    cmd = ['ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes', '-o',
           'ConnectTimeout=12', '-J', 'jumpServer', 'surf3-new', 'python3 -B - ' +
           ' '.join('/mnt/data3/surf3/' + s for s in campaigns)]
    script = b'\n'.join((here / name).read_bytes() for name in
                        ('route-audit-source.py', 'timing-replay-export.py', 'replay-v4.py'))
    source = b"__name__ = 'archive_host'\n" + script + b'\nexport_journals()\n'
    raw = subprocess.run(cmd, input=source, stdout=subprocess.PIPE, check=True)
    out.mkdir(parents=True, exist_ok=True)
    # Cross-check the legacy exposure tool with the identical 34 input streams.
    registered = b'\n'.join(raw.stdout.splitlines()[:len(legacy)])
    subprocess.run(['node', here.parent / 'evolution/history-exposure.mjs', out],
                   input=registered, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(['node', here / 'replay-v4.mjs', out], input=raw.stdout, check=True)


if __name__ == '__main__':
    replay()
