from pathlib import Path
import json,time
R=Path(__file__).resolve().parent
def read(p,default=None):
    return json.loads(p.read_text()) if p.exists() else default
old={row['task']:row for row in read(R/'historical-v9.json',[])}
records=[]
for task in ['chess-best-move','gcode-to-text','polyglot-c-py']:
    trials=[p for p in (R/'jobs'/('thld-'+task)).glob(task+'__*') if p.is_dir()]
    row=dict(task=task,phase='queued')
    if task in old:
        b=old[task]['usage']
        row.update(hld_reward=old[task]['native']['verifier_result']['rewards']['reward'],hld_known_tokens=sum(b[k] for k in ['inputTokens','outputTokens','cacheReadTokens','cacheWriteTokens']),hld_requests=b['requests'],hld_unknown_usage=b['unknownUsageRequests'])
    if trials:
        assert len(trials)==1
        d=trials[0];p=d/'agent/thld/requests.jsonl'
        calls=[json.loads(x) for x in p.read_text().splitlines() if x.strip()] if p.exists() else []
        settled=[c for c in calls if c.get('event')=='settled']
        native=read(d/'result.json',{});method=read(d/'agent/thld/result.json',{})
        reward=(native.get('verifier_result') or {}).get('rewards',{}).get('reward')
        report=read(d/'verifier/ctrf.json',{})
        row.update(phase='finished' if native else 'running',trial=str(d),thld_tokens=sum(c.get('tokens',0) for c in settled),thld_responses=len(settled),thld_unknown=sum(c['status']=='unknown' for c in settled),thld_reward=reward,tests=report.get('results',{}).get('summary'),method_status=method.get('status'),method_error=method.get('error'),native_exception=native.get('exception_info'),lifecycle=read(d/'lifecycle.json',{}).get('stage'))
    records.append(row)
result=dict(finished=(R/'finished.json').exists(),time=time.time(),records=records,scope='Frozen untrained THLD; one paid attempt per task; historical HLD v9 had incomplete usage. Budgets, sampling and dates differ.')
(R/'comparison.json').write_text(json.dumps(result,indent=2))
print(json.dumps(result))
