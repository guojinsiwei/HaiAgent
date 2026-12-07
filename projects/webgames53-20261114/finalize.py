import collections,csv,json,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent
def verify():
    tasks=[t['id'] for t in json.loads((R/'base53.json').read_text())]
    assert len(tasks)==len(set(tasks))==53
    totals={};rows=[]
    for m in ('agent-s3','zh-b'):
        cnt=collections.Counter()
        for tid in tasks:
            slug='maze-all' if tid=='maze/*' else tid
            first=R/'dispatch'/m/slug
            second=R/'retry-once'/m/slug
            def read(d):
                p=d/'result.json'
                if not p.is_file():return None
                a=json.loads(p.read_text());assert (a['method'],a['task'])==(m,tid)
                if a.get('score') in (0,1):assert type(a['steps']) is int and 0<=a['steps']<=15
                else:assert a.get('score') is None and a.get('error')
                return a
            a=read(first)
            if a is None:return False
            if a.get('error'):
                b=read(second)
                if b is None:return False
                cnt['first_engineering']+=1;cnt['retry_count']+=1
                cnt['retry_scored' if b.get('score') in (0,1) else 'retry_failed']+=1
            else:
                assert not second.exists();cnt['first_scored']+=1;b=a
            cnt['cases']+=1
            if b.get('score') in (0,1):cnt['valid']+=1;cnt['success']+=b['score']
            else:cnt['missing']+=1
            rows.append(dict(method=m,task=tid,first_score=a.get('score'),first_error=a.get('error',''),retried=(a is not b),final_score=b.get('score'),final_steps=b.get('steps'),final_error=b.get('error','')))
        assert cnt['cases']==53 and cnt['valid']+cnt['missing']==53 and cnt['first_engineering']==cnt['retry_count']
        totals[m]=dict(cnt)
    with (R/'final-results.csv').open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
    (R/'final-verified.json').write_text(json.dumps(dict(time=time.time(),methods=totals,cases=len(rows)),indent=2))
    print(json.dumps(totals),flush=True);return True
while not verify():time.sleep(10)
