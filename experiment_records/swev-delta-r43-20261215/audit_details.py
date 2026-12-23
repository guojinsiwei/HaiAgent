"""Offline diagnostics from completed jobs. No model calls, secrets or raw prompts."""
from collections import Counter
import json
from pathlib import Path


def read_records(file):
    with file.open('rb') as log:
        for line in log:
            if line.strip():
                yield json.loads(line)


def audit(directory):
    root = directory / 'audit'
    official = json.loads((root / 'official.json').read_bytes())
    task, arm = directory.parent.name, directory.name
    assert official['id'] == task
    journal, = (root / 'kz').glob('*.jsonl')
    count = Counter()
    pending = None
    triggers = Counter()
    advisory_reason = None
    last_model_decision = None
    for event in read_records(journal):
        tag = event['event']
        if tag in ('semantic_route_switched', 'semantic_route_selected'):
            pending = None
            if event.get('from') and event.get('to') and event['from'] != event['to']:
                cause = event.get('trigger') or {}
                kind = 'counterexample' if cause.get('counterexample') else cause.get('kind', 'other')
                triggers[kind] += 1
                pending = (event['to'], kind)
        elif tag == 'semantic_route_action' and pending and pending[0] == event['route_id']:
            count['switch_followed_by_action'] += 1
            if pending[1] == 'counterexample':
                count['counterexample_switch_followed_by_action'] += 1
            pending = None
        elif tag == 'critic_contrast_result':
            count['contrasts'] += 1
            count['paired_checks'] += int(bool(event.get('paired')))
        elif tag == 'critic_review':
            last_model_decision = (event.get('verdict') or {}).get('decision')
            count['model_accepts'] += int(last_model_decision == 'accept')
            count['controller_accepts'] += int(event.get('accepted') is True)
            count['rounds'] += 1
        elif tag == 'completion_advisory_unchanged':
            advisory_reason = event.get('reason')
    # Break down actual settled usage by *time* relative to the first critic call.
    # Later solver calls are not automatically interventions by the critic.
    requests, settlements = {}, {}
    for event in read_records(root / 'provider-events.jsonl'):
        if event['event'] == 'request':
            requests[event['lease']] = (event['role'], event['time'])
        elif event['event'] == 'settlement_accepted':
            settlements[event['lease']] = event['tokens']
    assert set(requests) == set(settlements)
    first = min((t for role,t in requests.values() if role == 'critic'), default=float('inf'))
    for lease, (role, when) in requests.items():
        if when >= first:
            count['from_first_review_tokens'] += settlements[lease]
            if role != 'critic':
                count['noncritic_from_first_review_tokens'] += settlements[lease]
    return dict(task=task, arm=arm, score=official['score'], tests=official['tests'],
                counts=dict(count), switches=dict(triggers), tokens=sum(settlements.values()),
                advisory_reason=advisory_reason, last_model_decision=last_model_decision)


if __name__ == '__main__':
    rows = []
    for f in sorted(Path('runs').glob('*/*/phase.json')):
        if json.loads(f.read_bytes())['phase'] == 'scored':
            rows.append(audit(f.parent))
    print(json.dumps(rows, ensure_ascii=True, separators=(',', ':')))
