"""Report official paired scores and physical-request Token totals."""
import collections
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARMS = ('hld-new','delta2')


def read(path):
    return json.loads(path.read_text()) if path.is_file() else {}


def events(path):
    if not path.is_file():
        return []
    lines = path.read_bytes().splitlines(keepends=True)
    return [json.loads(row) for row in lines if row.strip() and row.endswith(b'\n')]


def identity_counts(records):
    requests = {e['lease']:e.get('requested_model') for e in records if e['event']=='request'}
    # Older runs recorded only the returned model.
    metadata = {e['lease']:{'returned_model':e.get('model')} for e in records
                if e['event']=='relay_response_metadata'}
    metadata.update({e['lease']:e for e in records if e['event']=='llm_identity'})
    counts = collections.Counter()
    for lease, requested in requests.items():
        record = metadata.get(lease, {})
        version, snapshot = record.get('model_version'), record.get('model_snapshot')
        version_status = record.get('model_version_status')
        if not version_status:
            version_status = 'disclosed' if version or snapshot else (
                'not_disclosed' if record else 'no_response_metadata')
        counts[(requested,record.get('returned_model'),version,snapshot,version_status,
                record.get('system_fingerprint'))] += 1
    fields = ('requested_model','returned_model','model_version','model_snapshot',
              'model_version_status','system_fingerprint')
    return [dict(zip(fields,key), requests=n) for key,n in counts.items()]


def token_usage(live):
    provider = events(live/'provider-events.jsonl')
    physical = [e['lease'] for e in provider if e['event']=='request']
    attempting = [e for e in provider if e['event']=='settlement_attempt']
    accepted = collections.Counter(e['lease'] for e in provider if e['event']=='settlement_accepted')
    known = {e['lease']:e['tokens'] for e in attempting
             if e.get('usage_known') is True and type(e.get('tokens')) is int and e['tokens'] >= 0}
    settled = set(physical).intersection(known,accepted)
    shape = [e for e in events(live/'route.jsonl') if e['event']=='request_shape']
    complete = (bool(shape) and len(physical)>=len(shape) and all(e.get('model')=='deepseek-flash' for e in shape)
                and len(physical)==len(set(physical))==len(attempting)==len(settled)
                and set(known)==set(accepted)==settled and all(n==1 for n in accepted.values()))
    total = sum(known[lease] for lease in settled)
    return dict(tokens=total if complete else None,known_tokens=total,
                requests=len(physical),settlement_complete=complete)


def collect(row, protocol, locks, root=ROOT):
    output = {key:row[key] for key in ('arm','task','job','state')}
    output.update(score=None,tokens=None,branches=0,comparison_receipts=0)
    result = row.get('result', {})
    output['reason'] = result.get('reason') or result.get('exception_type')
    info = [p.parent for p in (root/'jobs'/row['job']).glob('*/config.json')]
    if len(info)!=1:
        return output
    trial = info[0]
    live = trial/'agent/live'
    output['trial'] = str(trial)
    output['model_identities'] = identity_counts(events(live/'provider-events.jsonl'))
    if row['state'] not in ('done','engineering_failure'):
        output['requests'] = (row.get('live') or {}).get('requests')
        return output
    output.update(token_usage(live))
    proof = read(live/'loaded-candidate.json')
    lock = locks[row['arm']]
    source_ok = proof.get('method')==lock['method'] and proof.get('loaded')=={
        module:lock['sources'][module] for module in lock['modules']}
    if row['arm']=='delta2':
        try:
            route_rows = [event for journal in (live/'kz').glob('*.jsonl') for event in events(journal)]
        except PermissionError:
            route_rows = []
        pins = [event for event in route_rows if event['event']=='delta2_workflow_loaded']
        pin = protocol['workflow']
        source_ok = source_ok and bool(pins) and all(
            e['workflowId']==pin['programId'] and e['validationId']==pin['validationId']
            and e['sourceHash']==pin['engineSourceHash'] and e['taskId']==row['task'] for e in pins)
        output['branches'] = sum(e['event']=='delta2_workflow_executed' and len(e['nodes'])>1 for e in route_rows)
        output['comparison_receipts'] = sum(e['event']=='delta2_comparison_observed' for e in route_rows)
    output['source_verified'] = source_ok
    official = read(trial/'result.json')
    reward = (official.get('verifier_result') or {}).get('rewards',{}).get('reward')
    official_file = trial/'verifier/reward.txt'
    raw = float(official_file.read_text()) if official_file.is_file() else read(trial/'verifier/reward.json').get('reward')
    if (source_ok and official.get('task_name')==row['task'] and 'exception_info' in official
        and official['exception_info'] is None and result.get('lifecycle_status')=='succeeded'
        and type(reward) in (int,float) and reward==raw==result.get('reward')
        and (result.get('engineering_clean') or reward==1)):
        output['score']=reward
    return output


def totals(rows, population):
    complete = [pair for pair in rows if all(pair[arm]['tokens'] is not None for arm in ARMS)]
    return dict(tasks=len(rows), planned=population, metered_pairs=len(complete),
                success={arm:sum(pair[arm]['score']==1 for pair in rows) for arm in ARMS},
                tokens={arm:sum(pair[arm]['tokens'] for pair in complete) for arm in ARMS} if complete else None)


def main():
    health = read(ROOT/'health.json')
    protocol = read(ROOT/'protocol.json')
    locks = read(ROOT/'algorithm-source-lock.json')['arms']
    expansion = read(ROOT/'expansion.json')
    moved = set(expansion.get('moved_jobs',[]))
    rows = [collect(row,protocol,locks) for row in (health or read(ROOT/'claimed-pending.json'))['rows']
            if row['job'] not in moved]
    state = health.get('state','staged')
    active = health.get('active',[])
    if expansion:
        shard = ROOT.with_name(expansion['shard'])
        shard_health = read(shard/'health.json')
        shard_queue = (shard_health or read(shard/'claimed-pending.json'))['rows']
        if (set(row['job'] for row in shard_queue)!=moved or
            read(shard/'protocol.json')['workflow']!=protocol['workflow'] or
            read(shard/'algorithm-source-lock.json')['arms']!=locks):
            raise ValueError('Expansion receipt does not match the original paired experiment')
        rows += [collect(row,protocol,locks,root=shard) for row in shard_queue]
        active += shard_health.get('active',[])
        if state == 'drained':
            state = shard_health.get('state','staged')
        elif state == 'draining' and shard_health.get('state') == 'running':
            state = 'running'
    rerun = read(ROOT/'rerun.json')
    if rerun:
        retry_root = ROOT.with_name(rerun['shard'])
        retry_health = read(retry_root/'health.json')
        retry_queue = (retry_health or read(retry_root/'claimed-pending.json'))['rows']
        replaced = set(rerun['jobs'])
        if (set(row['job'] for row in retry_queue)!=replaced or
            read(retry_root/'protocol.json')['workflow']!=protocol['workflow'] or
            read(retry_root/'algorithm-source-lock.json')['arms']!=locks):
            raise ValueError('Rerun receipt does not match the original paired experiment')
        rows = [row for row in rows if row['job'] not in replaced]
        rows += [collect(row,protocol,locks,root=retry_root) for row in retry_queue]
        active += retry_health.get('active',[])
        if state in ('drained','finished'):
            state = retry_health.get('state','staged')
    by_key = {(row['task'],row['arm']):row for row in rows}
    pairs = [dict(task=task,**{arm:by_key[task,arm] for arm in ARMS}) for task in protocol['selection']]
    scored = [pair for pair in pairs if all(pair[arm]['score'] is not None for arm in ARMS)]
    both = [pair for pair in scored if all(pair[arm]['score']==1 for arm in ARMS)]
    report = dict(state=state,time=health.get('updated_utc'),active=active,
                  configured_model=protocol['model'],model_endpoint=protocol['endpoint'],
                  counts={arm:dict(collections.Counter(row['state'] for row in rows if row['arm']==arm)) for arm in ARMS},
                  paired=totals(scored,len(pairs)),common_pass=totals(both,len(both)),pairs=pairs)
    print(json.dumps(report,indent=2))


if __name__=='__main__':
    main()
