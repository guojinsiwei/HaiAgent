"""Read-only combined report. Keep the original five incomplete attempts out of paired metrics."""
from pathlib import Path
import hashlib,json,os
from status import ROOT,read,report,ARMS
control=Path(__file__).resolve().parent
meta=read(control/'repair5-ready.json')
extra=Path(meta['campaign'])
assert hashlib.sha256((ROOT/'admissions.json').read_bytes()).hexdigest()==meta['primaryAdmissions']
assert hashlib.sha256((extra/'ready.json').read_bytes()).hexdigest()==meta['seal']
old=report(ROOT,True)
new=report(extra,True)
def key(r):return r['arm'],r['task']
expected={key(r):r for r in meta['issues']}
kept={key(r):r for r in old['rows'] if r['valid']}
fresh={key(r):r for r in new['rows'] if r['state']!='historical'}
assert len(kept)==31 and len(fresh)==5 and fresh.keys()==expected.keys() and not kept.keys() & fresh.keys()
queue=read(extra/'admissions.json')
for r in queue['rows']:
    if key(r) in fresh:
        assert r['job']==expected[key(r)]['newJob'] and r.get('attempt_id')!=expected[key(r)]['oldAttempt']
        item=fresh[key(r)]
        item['attempt']=r.get('attempt_id')
        if key(r)==('v3','polyglot-c-py') and item['attempt']=='70003d90b42045f388c74eda450f7a90':
            # Accept the official score once, without imputing the missing final usage.
            result,=(extra/'jobs'/r['job']).glob('*/result.json')
            trial=read(result)
            assert trial['task_name']==r['task'] and item['bound'] and item['loaded'] and item['policy_ok']
            assert read(result.parent/'lifecycle.json')['attempt_id']==item['attempt']
            reward=trial['verifier_result']['rewards']['reward']
            assert reward==r['result']['reward']==float((result.parent/'verifier/reward.txt').read_text())==1
            item.update(score=reward,checksum=trial['task_checksum'],score_only=True,retry_needed=False)
        for live in (extra/'jobs'/r['job']).glob('*/agent/live'):
            wires=(live/'relay-wire.jsonl')
            if wires.is_file():
                item['fresh_h2']=sum(b'"fresh":true' in line and b'"alpn":"h2"' in line for line in wires.read_bytes().splitlines())
            if r['state']=='running' and 'log_incomplete' in item['issues'] and any(
                not os.access(p,os.R_OK) for p in (live/'kz').glob('*.jsonl')):
                item['policy_log']='container_private_until_exit'
    else:assert r['state']=='historical' and not r.get('attempt_id')
items={**kept,**fresh}
for item in items.values():
    item['score_valid']=item['valid'] or item.get('score_only',False)
    item['usage_complete']=item['valid']
scores={}
metered=[]
for t in read(ROOT/'timing-plan.json')['tasks']:
    group=[items[a,t] for a in ARMS]
    if all(r['score_valid'] for r in group):
        assert len({r['checksum'] for r in group})==1
        scores[t]={r['arm']:int(r['score']) for r in group}
        if all(r['usage_complete'] for r in group):metered.append(t)
def metric(tasks):
    complete=[t for t in tasks if t in metered]
    return {a:dict(count=len(tasks),passed=sum(scores[t][a] for t in tasks),
                   token_count_tasks=len(complete),tokens=sum(items[a,t]['tokens'] for t in complete)) for a in ARMS}
out={k:new[k] for k in ['time','state','supervisor_alive','hold','halt_reason','versions','ingress']}
out['all_scored']={a:dict(count=len(rows),passed=sum(int(r['score']) for r in rows))
                   for a in ARMS for rows in [[r for r in items.values() if r['arm']==a and r['score_valid']]]}
out['excluded_from_paired_tokens']=[t for t in scores if t not in metered]
out.update(kept=31,replacements=list(fresh.values()),spending=queue['spending'],paired=metric(scores),
           joint=metric([t for t,v in scores.items() if all(v.values())]),scores=scores)
print(json.dumps(out,separators=(',',':')))
