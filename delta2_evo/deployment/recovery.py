"""Single fresh retry for a quarantined, fully metered response-ID conflict."""
import json
from pathlib import Path

def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line]

def retryable(study, job):
    base = Path(study)
    attempts = base / 'attempts' / job['id']
    if (base / 'results' / job['id']).exists() or not attempts.is_dir():
        return False
    children = list(attempts.iterdir())
    if len(children) != 1 or children[0].name == 'in-flight':
        return False
    previous = children[0]
    audit = previous / 'audit'
    if any((audit / name).exists() for name in ('official.json','run.json','budget-stop.json')):
        return False
    try:
        reason = 'gpt_response_id_changed'
        if json.loads((previous / 'job.json').read_bytes()) != job:
            return False
        if json.loads((audit / 'provider-stop.json').read_bytes()) != dict(kind='protocol',reason=reason):
            return False
        events = rows(audit / 'provider-events.jsonl')
        # Do not multiply the transport's bounded regeneration by an automatic
        # second full solve, or replay a provider refusal with a missing bill.
        if any(e['event'] in ('stream_retry','reconciliation_required') or
               e.get('retryOf') or e.get('error_code')=='cyber_policy' for e in events):
            return False
        ledger = rows(audit / 'host-ledger.jsonl')
        if any(e[k] != job[k] for e in events for k in ('experiment','task','arm')):
            return False
        def index(source, event):
            items = [e for e in source if e['event']==event]
            result = {e['lease']:e for e in items}
            if len(items)!=len(result):
                raise ValueError('duplicate receipt')
            return result
        requests = index(events,'request')
        settled = index(events,'settlement_accepted')
        host = index(ledger,'settled')
        responses = index(events,'response')
        released = index(events,'release')
        if not requests or any(set(table)!=set(requests) for table in
                (host, settled, responses, index(ledger,'reserved'), index(events,'llm_identity'))):
            return False
        if any(settled[k]['usage'] != host[k]['usage'] or
               settled[k]['tokens'] != sum(host[k]['usage'].values()) for k in requests):
            return False
        last = next(reversed(requests))
        return (responses[last]['code']==reason and responses[last]['status']==200
                and responses[last]['complete'] is False and last not in released
                and all(responses[k]['complete'] and k in released for k in requests if k!=last))
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        return False
