"""Read the completed 25-task campaign and its pinned, officially scored V7 trials."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def summarize(trial, score_file, clean):
    live = trial / 'agent/live'
    state = read(live / 'shared-state.json')
    runs = sorted((live / 'kz').glob('*.jsonl'))
    assert runs
    events = sorted((json.loads(line) for file in runs for line in file.open(encoding='utf8')
                     if line.strip()), key=lambda e: e['time'])
    first = next((e['time'] for e in events if e['event'] == 'completion_intent'), None)
    shared = live / 'shared.jsonl'
    calls = [json.loads(line) for line in shared.open(encoding='utf8') if line.strip()]
    starts = [e for e in calls if e['event'] == 'request']
    score = read(score_file)
    reward = score['reward'] if 'original_trial' in score else score['verifier_result']['rewards']['reward']
    assert reward in (0, 1)
    keys = ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')
    return dict(trial=str(trial), official_file=str(score_file), reward=reward, engineering_clean=clean,
                tokens={k:state[k] for k in keys}, known_tokens=sum(state[k] for k in keys),
                unknown_requests=state['unknownUsageRequests'], requests=state['requests'], tools=state['tools'],
                request_roles=Counter(e.get('role','unknown') for e in starts),
                first_submit=first, requests_after_first_submit=sum(e['time'] >= first for e in starts) if first else None,
                events=Counter(e['event'] for e in events),
                reviews=Counter((e.get('critic') or {}).get('decision','unknown') for e in events
                                if e['event']=='completion_review'),
                journal_hashes={p.name:digest(p) for p in runs+[shared,live/'dsh.jsonl']},
                official_sha256=digest(score_file),usage_sha256=digest(live/'shared-state.json'))


def audit(root):
    index = {t['name']: t['baseline'] for t in read(root/'historical-control.json')['tasks']}
    initial = read(root/'reduced12/scope.json')
    addition = read(root/'expanded25/scope.json')['additional']
    names = set(initial['already_started']) | set(initial['additional']) | set(addition)
    h = read(root/'health.json')
    assert h['state']=='finished' and len(names)==25
    pairs = {}
    for row in h['rows']:
        name = row['task']
        if name not in names:
            assert not row.get('attempt_id')
            continue
        assert row['arm']=='hld-new' and name not in pairs and row['attempt_id']
        b = index[name]
        trial, = (root/'jobs'/row['job']).glob('*/result.json')
        new = summarize(trial.parent,trial,row['engineering_clean'])
        old = summarize(Path(b['trial']),Path(b['official_result']),b['engineering_clean'])
        assert old['usage_sha256']==b['usage_sha256'] and old['official_sha256']==b['result_sha256']
        assert old['reward']==b['reward'] and new['reward']==row['result']['reward']
        assert old['known_tokens']==b['known_tokens']
        pairs[name]=dict(new=new,v7=old,same_transport=b['latest_provider_guard'],additional=name in addition)
    assert set(pairs)==names
    return dict(campaign=root.name,finished=h['updated_utc'],pairs=pairs)


if __name__=='__main__':
    print(json.dumps(audit(Path(sys.argv[1])),sort_keys=True))
