from pathlib import Path
import csv,json,collections
R=Path(__file__).resolve().parent
tasks=json.loads((R/'base53.json').read_text())
rows=[]
for method in ('agent-s3','zh-b'):
    for task in tasks:
        tid=task['id']; d=R/'dispatch'/method/('maze-all' if tid=='maze/*' else tid)
        def read(name):
            path=d/name
            return json.loads(path.read_text()) if path.is_file() and path.stat().st_size else {}
        c=read('claim.json'); res=read('result.json')
        events=(d/'events.log').read_text().splitlines() if (d/'events.log').exists() else []
        status=('scored' if res.get('score') in (0,1) else 'engineering' if res.get('error') or (d/'relay-error.txt').exists() else 'claimed' if c else 'pending')
        err=str(res.get('error',''))[:200]
        fault=('workflow_call_limit' if 'call limit' in err else 'incomplete_model_output' if 'incomplete model output' in err else 'model_service' if 'model transport' in err else 'relay' if (d/'relay-error.txt').exists() else 'action_or_runtime' if err else '')
        rows.append(dict(method=method,task=tid,host=c.get('host',''),status=status,score=res.get('score'),gui_steps=res.get('steps'),model_responses=sum(e.endswith(' response') for e in events),fault=fault,error=err))
        d=R/'retry-once'/method/d.name
        retry=read('result.json')
        rr=('scored' if retry.get('score') in (0,1) else 'engineering' if retry.get('error') or (d/'relay-error.txt').exists() else 'claimed' if (d/'claim.json').exists() else 'pending' if status=='engineering' else '')
        rows[-1].update(retry_status=rr,retry_score=retry.get('score'),retry_steps=retry.get('steps'),retry_error=str(retry.get('error',''))[:200],final_score=res.get('score') if status=='scored' else retry.get('score'))
with (R/'results.csv.tmp').open('w',encoding='utf-8-sig',newline='') as f:
    w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
(R/'results.csv.tmp').replace(R/'results.csv')
for m in ('agent-s3','zh-b'):
    a=[r for r in rows if r['method']==m]
    print(m,dict(collections.Counter(r['status'] for r in a)), 'success',sum(r['score']==1 for r in a),'responses',sum(r['model_responses'] for r in a))
