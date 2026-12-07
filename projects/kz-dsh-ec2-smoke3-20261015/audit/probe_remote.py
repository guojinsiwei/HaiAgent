"""Read only current campaign status; never inspect credentials or prompts."""
from pathlib import Path
import json
import collections

r = Path('/mnt/sdb/home/lizh639/tb4-kz-dsh-engineering-smoke3-20261015')
h = json.loads((r / 'health.json').read_text())
out = {k: h.get(k) for k in ('state', 'updated_utc', 'pid', 'auth_paused', 'summary', 'phase')}
out['rows'] = []
for row in h['rows']:
    result = {k: row.get(k) for k in ('task', 'state', 'stage', 'job')}
    if row.get('result'):
        result['result'] = {k: row['result'].get(k) for k in ('engineering_clean', 'reward', 'exception_type', 'requests', 'actual_http_attempts', 'tools')}
    for live in (r / 'jobs' / row['job']).glob('*/agent/live'):
        p = live / 'shared-state.json'
        if p.exists():
            state = json.loads(p.read_text())
            result['usage'] = {k: state.get(k) for k in ('requests', 'tools', 'usage')}
        statuses = collections.Counter()
        attempts = 0
        p = live / 'route.jsonl'
        if p.exists():
            for line in p.read_text().splitlines():
                try:
                    item = json.loads(line)
                except ValueError:
                    continue
                if item.get('event') == 'request_shape':
                    attempts += 1
                if item.get('event') == 'response':
                    statuses[str(item.get('status'))] += 1
        result['http_attempts'] = attempts
        result['http_statuses'] = dict(statuses)
    out['rows'].append(result)
print(json.dumps(out, indent=2))
