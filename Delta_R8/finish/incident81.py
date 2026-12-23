"""Read-only, single-incident manifest for the interrupted R8.1 validation."""
from hashlib import sha256
import json
from pathlib import Path

TAG = 'f57cd5337d56976e446f6f0203097f1e01c473282a7e66b3ed8d92d3ce9ac109'
LOCK = '981d93f950237607128d822e1104441656909ede09267ab09b2c17d18a1192a8'
RECEIPTS = 'd63466ed7ae3a23c9d8361689ebd98df13e538cf52d39d2411b7ee1385b30258'


def _digest(data):
    return sha256(json.dumps(data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _read(path):
    return json.loads(path.read_bytes())


def _last_failure(outcome, raw):
    events = [json.loads(line) for line in raw.splitlines()]
    _check(all(e['experiment'] == outcome['experiment'] and e['task'] == outcome['task']
               for e in events), 'foreign event')
    bad, = [e for e in events if e['event'] == 'reconciliation_required']
    lease = bad['lease']
    requests = [e for e in events if e['event'] == 'request']
    paid = [e for e in events if e['event'] == 'settlement_accepted']
    _check(events[-1] == bad and bad['output_delivered'] is False and
           requests[-1]['lease'] == lease and
           len(requests) == len({e['lease'] for e in requests}) == outcome['requests'] and
           len(paid) == outcome['settled'] == len(requests)-1 and
           {e['lease'] for e in requests[:-1]} == {e['lease'] for e in paid} and
           sum(e['tokens'] for e in paid) == outcome['physical'], 'inconsistent ledger')
    last = [e for e in events if e.get('lease') == lease]
    response, = [e for e in last if e['event'] == 'response']
    _check(response['complete'] is False and response['usage_state'] == 'missing' and
           response['code'] == bad['reason'] == outcome['reason'] and
           response['code'] in {'gpt_stream_missing_final_receipt', 'gpt_stream_idle_timeout',
                                'gpt_invalid_sse_json', 'gpt_stream_transport_error'}, 'failure changed')
    ids = [e['ids'].get('x-request-id') for e in last if e['event'] == 'response_headers']
    return dict(unresolved_lease=lease, request_id=ids[0] if ids else None,
                response_id=response.get('response_id'), role=requests[-1]['role'],
                request_hash=requests[-1]['request_hash'], elapsed_ms=response['elapsed_ms'])


def inspect_old(root):
    """Call under both original locks before archiving the automatic HOLD."""
    root = Path(root)
    _check(not any((root / m).exists() for m in ('STOP', 'USER-STOP')), 'operator stop')
    hold = _read(root/'HOLD')
    _check(hold == dict(reason='repeated engineering failures', errors={
        'gpt_stream_missing_final_receipt': 3, 'gpt_stream_idle_timeout': 1}), 'unexpected hold')
    p = _read(root/'progress.json')
    _check(p['phase'] == 'validation81' and p['status'] == 'held' and p['active'] == []
           and p['counts'] == {'error': 11} and p['passes'] == 0, 'not drained')
    lock = _read(root/'validation81-lock.json')
    batch = _read(root/'validation81-cases.json')
    cases = batch['cases']
    _check(_digest(lock) == LOCK and _digest(cases) == lock['jobs'] and
           p['experiment'] == batch['tag'] == TAG ==
           _digest([_read(root/'campaign.json'), 'validation81', cases]), 'batch mismatch')
    failed, blocked, waiting, receipts = {}, {}, [], {}
    for case in cases:
        task, slot = case['task'], case['slot']
        k = _digest([task, case['policy']])[:20]
        d = root/'runs'/k
        _check(lock['assignment'][task][slot] == k and not d.is_symlink(), 'wrong job')
        if not d.exists():
            waiting.append(k)
            continue
        z = _read(d/'outcome.json')
        audit = d/'child/audit'
        _check(_read(d/'source.json') == dict(campaign=TAG, case=case) and
               z['status'] == 'error' and z['task'] == task and z['slot'] == slot and
               z['experiment'] == _digest([TAG, task, case['policy']]) and
               not (audit/'official.json').exists(), 'not an ungraded failure')
        record = {f:z[f] for f in ('task','slot','reason','physical','experiment','requests','settled')}
        f = audit/'provider-events.jsonl'
        raw = f.read_bytes() if f.exists() else None
        receipts[k] = [_digest(z), sha256(raw).hexdigest() if raw is not None else None]
        if raw is None:
            _check(z['reason'] == 'ValueError' and z['requests'] == z['settled'] == z['physical'] == 0
                   and (d/'failure.log').read_text().rstrip().endswith('ValueError: paid entry held'),
                   'unexpected pre-request error')
            blocked[k] = dict(record, reason='paid entry held')
        else:
            failed[k] = dict(record, **_last_failure(z, raw))
    _check(_digest(receipts) == RECEIPTS and waiting == p['waiting'] and
           (len(failed), len(blocked), len(waiting)) == (9, 2, 5), 'incident drift')
    return dict(old_tag=TAG, failed=failed, blocked=blocked, waiting=waiting,
                old_physical=sum(x['physical'] for x in failed.values()), unsettled=len(failed))
