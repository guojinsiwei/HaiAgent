"""Report official scores separately from partial usage and infrastructure errors."""
from pathlib import Path
import json, collections, time
B=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_bytes()) if p.is_file() else {}
def stream(p):
    if not p.is_file():return []
    return [json.loads(z) for z in p.read_bytes().splitlines(keepends=True) if z.endswith(b'\n')]
plan=read(B/'design.json')
print('campaign',B.name,plan.get('id'),'scheduled',len(read(B/'schedule.json')),'closed',bool(read(B/'end.json')))
print('switches',[p.name for p in (B,B.parent) for p in p.iterdir() if p.name in ('HOLD','DRAIN','STOP','USER-STOP','PAID_START_HOLD')])
for arm in plan.get('arms',[]):
    stats=collections.Counter()
    versions=collections.Counter()
    cases=collections.defaultdict(list)
    for j in read(B/'schedule.json'):
        if j['arm']!=arm:continue
        d=B/'runs'/j['id']
        grade=read(d/'audit/official.json')
        failure=read(d/'engineering.json')
        rows=stream(d/'physical.jsonl')
        ok=[r for r in rows if r['event']=='ok']
        if grade:
            stats['graded']+=1
            stats['passed']+=grade['score']
            stats['graded_tokens']+=sum(r['tokens'] for r in ok)
            cases[j['task']].append(grade['score'])
        elif failure:
            stats['engineering']+=1
            print(j['task'],arm,j['repeat'],failure['error'])
        elif d.is_dir():
            stats['started_no_score']+=1
            stats['with_model_reply']+=int(bool(ok))
            stats['tool_results']+=sum(e.get('type')=='tool_result' for e in stream(d/'audit/dsh.jsonl'))
        else:stats['queued']+=1
        for r in ok:
            versions[(r['route']['peer'],r['returned'],r['version'],r['snapshot'],r['fingerprint'],r['temperature'],r.get('echo'))]+=1
            stats['all_tokens']+=r['tokens']
        stats['errors']+=sum(r['event']=='error' for r in rows)
    print(arm,dict(stats),dict(versions),dict(cases))
