"""Run on the archive host, passing the retired and parent campaign directories."""
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path


def read(p):
    return json.loads(p.read_bytes())


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def row(trial,score_path):
    live=trial/'agent/live'
    files=sorted((live/'kz').glob('*.jsonl'))
    assert files and (live/'dsh.jsonl').stat().st_size
    events=sorted((json.loads(line) for p in files for line in p.open() if line.strip()),key=lambda e:e['time'])
    shared=[json.loads(line) for line in (live/'shared.jsonl').open() if line.strip()]
    requests=[x for x in shared if x['event']=='request']
    intent=next((e['time'] for e in events if e['event']=='completion_intent'),None)
    state=read(live/'shared-state.json')
    score=read(score_path)
    reward=score.get('reward') if 'original_trial' in score else score['verifier_result']['rewards']['reward']
    assert reward in (0,1)
    return dict(trial=str(trial),reward=reward,requests=state['requests'],
        roles=dict(Counter(x.get('role','unknown') for x in requests)),
        after_first_submit=sum(x['time']>=intent for x in requests) if intent else None,
        switches=sum(e['event']=='semantic_route_switched' for e in events),
        reviews=dict(Counter(e['critic']['decision'] for e in events if e['event']=='completion_review')),
        known_tokens=sum(state[k] for k in ('inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens')),
        unknown_usage=state['unknownUsageRequests'],official_sha256=sha(score_path),
        journals={p.name:sha(p) for p in [*files,live/'dsh.jsonl',live/'shared.jsonl',live/'shared-state.json']})


def trials(root):
    h=read(root/'health.json')
    assert h['state']=='finished'
    return {j['task']:next((root/'jobs'/j['job']).glob('*/result.json')) for j in h['rows'] if j.get('attempt_id')}


def compare(retired,parent):
    recent,prior=trials(retired),trials(parent)
    assert len(recent)==8 and recent.keys()<=prior.keys()
    pins={v['name']:v['baseline'] for v in read(retired/'historical-control.json')['tasks']}
    out={}
    for task,score in recent.items():
        pin=pins[task]
        old=row(Path(pin['trial']),Path(pin['official_result']))
        assert old['official_sha256']==pin['result_sha256'] and old['journals']['shared-state.json']==pin['usage_sha256']
        out[task]={'v7':old,'parent':row(prior[task].parent,prior[task]),'retired':row(score.parent,score)}
    return out


if __name__=='__main__':
    print(json.dumps(compare(*map(Path,sys.argv[1:])),sort_keys=True))
