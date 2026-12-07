"""Collect only non-sensitive source, task, usage and dispatch receipts on 236."""
from datetime import datetime, timezone
import json
from pathlib import Path

ROOT = Path('/mnt/sdb/home/lizh639/tb2-v7-relaycore-flash-eight-20261205')


def read(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, ValueError):
        return {}


def records(path):
    if not path.exists():
        return []
    data = []
    for line in path.read_text().splitlines():
        try:
            data.append(json.loads(line))
        except ValueError:
            continue
    return data


def collect():
    health = read(ROOT/'health.json')
    budget = read(ROOT/'budget-profile.json')
    validation = read(ROOT/'validation.json')
    output = {'captured_utc':datetime.now(timezone.utc).isoformat(), 'campaign':str(ROOT),
              'validation':validation, 'verifier_commit':read(ROOT/'protocol.json')['commit'],
              'queue':{k:health.get(k) for k in ('state','pid','phase','spending','summary')},
              'configured_limits':{k:budget[k] for k in ('requests_per_task','tools_per_task','max_output_tokens','rate_basis','input_ceiling_tokens')},
              'runtime_sha256':read(ROOT/'ready.json')['files']['hld-old.tar.gz'],
              'provider_preflight':read(ROOT/'smoke/result.json'),
              'preflight_accounting':'Two independent real handshake requests. Per-task environment preflight uses synthetic credentials and original zero-spend ledger.',
              'tasks':[]}
    for row in read(ROOT/'admissions.json')['rows']:
        job = row['job']
        entry = {'task':row['task'], 'state':row['state'], 'preflight_ok':row.get('preflight_ok')}
        check = next((ROOT/'preflight'/('preflight-'+job)).glob('*/agent/live/loaded-candidate.json'),None)
        if check:
            entry['preflight_loaded_method'] = read(check).get('method')
        check = next((ROOT/'preflight'/('preflight-'+job)).glob('*/agent/live/budget-stop.json'),None)
        if check:
            entry['preflight_budget_stop'] = read(check).get('reason')
        live = next((ROOT/'jobs'/job).glob('*/agent/live'),None)
        if live:
            route = records(live/'route.jsonl')
            events = [i for i in route if i.get('event') == 'response']
            shape = next((i for i in route if i.get('event')=='request_shape'),{})
            entry['native_method'] = read(live/'loaded-candidate.json').get('method')
            entry['http_200'] = sum(i.get('status')==200 for i in events)
            entry['first_http200_utc'] = next((i['time'] for i in events if i.get('status')==200),None)
            entry['request_shape'] = {k:shape[k] for k in ('model','stream','thinking','temperature','max_tokens') if k in shape}
            entry['route_integrity'] = all(i.get('keyMatchesInput') and i.get('endpointMatches') for i in route if i.get('event')=='request') if shape else None
            state = read(live/'shared-state.json')
            entry['shared'] = {k:state[k] for k in ('requests','tools','inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens','unknownUsageRequests') if k in state}
        output['tasks'].append(entry)
    print(json.dumps(output,indent=2))


if __name__ == '__main__':
    collect()
