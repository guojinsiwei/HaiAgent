"""Read complete pre-decision windows on the previously exposed Monitor-off arm."""
from pathlib import Path
import hashlib
import json
import sys

root=Path('/mnt/data3/surf3/tb2-delta2-monitor12-20261213')
trials=[]
for job in json.loads((root/'health.json').read_bytes())['rows']:
    if job['arm']!='monitor-off':
        continue
    if job['state']!='done':
        trials.append(dict(task=job['task'],excluded='trial not finalized',events=[],evidence={}))
        continue
    [live]=(root/'jobs'/job['job']).glob('*/agent/live')
    [journal]=(live/'kz').glob('*.jsonl')
    pin=json.loads((live/'monitor-ablation.json').read_bytes())
    assert not pin['monitorEnabled'] and pin['task']==job['task'] and pin['policy']=={'version':2,'stallThreshold':3}
    evidence,checks={},{}
    events=[]
    bound=set()
    current=[]
    active=None
    sha=hashlib.sha256()
    definitions=RouteDefinitions()
    for line in journal.open('rb'):
        sha.update(line)
        event=json.loads(line)
        key=event['event']
        definitions.inspect_event(event)
        if key in ('semantic_route_selected','semantic_route_switched'):
            active=event['to']
            bound=set()
            current=[]
            checks={}
        if key in ('outcome','background_job_evidence') and isinstance(event.get('evidence'),dict):
            row=event['evidence'];evidence[row['id']]=row
        if key=='semantic_route_action' and event['route_id']==active:
            bound.add(event['callId'])
        if key=='semantic_route_observation' and event['callId'] in bound and event['route_id']==active:
            current.append(event['evidence_id'])
            bound.remove(event['callId'])
        if key=='delta_review_check_observed':
            checks[event['evidenceId']]=event['checks']
        if key=='delta_review_timing':
            assert active==event['routeId']
            events.append(dict(revision=event['revision'],clock=event['clock'],window=event['window'],nativeAction=event['nativeAction'],
                action=event['action'],reason=event['reason'],actions=event['actionsSinceReview'],unresolvedAction=event['unresolvedAction'],
                ids=current[-64:],checks=dict(checks),route=definitions.get(active)))
    trials.append(dict(task=job['task'],journal=str(journal),sha256=sha.hexdigest(),events=events,evidence=evidence))
json.dump(trials,sys.stdout,separators=(',',':'))
