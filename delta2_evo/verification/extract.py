"""Read only the original monitor-off journals. Export no task text, shell content or answers."""
from pathlib import Path
import hashlib
import json

root = Path('/mnt/data3/surf3/tb2-delta2-monitor12-20261213')
source = 'c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
traces = []
for job in json.loads((root / 'admissions.json').read_bytes())['rows']:
    if job['arm'] != 'monitor-off':
        continue
    assert job['engineering_clean']
    file, = (root / 'jobs' / job['job']).glob('*/agent/live/kz/*.jsonl')
    events, pinned = [], False
    with file.open('rb') as stream:
        for line in stream:
            e = json.loads(line)
            tag = e['event']
            if tag == 'delta_review_policy_loaded':
                assert e['sourceHash'] == source and e['policy'] == dict(version=2, stallThreshold=3)
                pinned = True
            if tag == 'semantic_planner_started':
                events.append(dict(type='start', kind=e['trigger']['kind']))
            if tag == 'semantic_route_evicted':
                events.append(dict(type='evict', route=e['route']['id']))
            if tag in ('semantic_route_selected', 'semantic_route_switched'):
                ev = [dict(route=x['route_id'], score=x['suitability'], disposition=x['disposition'],
                           current=x.get('assessment_source') != 'carried_history') for x in e.get('evaluations', [])]
                events.append(dict(type='select', source=e['source'], kind=e['trigger']['kind'],
                                   prior=e['from'], chosen=e['to'], proposals=e.get('proposed_ids', []), evaluations=ev))
            if tag == 'delta_review_timing':
                events.append(dict(type='timing', action=e['action'], reason=e['reason'],
                    improved=bool(e.get('recentImprovement') or (e.get('routeCondition') or {}).get('field')=='progress_signal'),
                    unresolved=e['unresolvedAction']))
    assert pinned
    traces.append(dict(journal=hashlib.sha256(file.read_bytes()).hexdigest(), events=events))
assert len(traces) == 12
print(json.dumps(dict(source=source,traces=traces),separators=(',',':')))
