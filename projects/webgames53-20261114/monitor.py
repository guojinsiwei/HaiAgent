"""Publish evidence snapshots when claims, verdicts, or the minute change."""
import collections,csv,json,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent
old=None
while True:
    p=subprocess.run([sys.executable,str(R/'report.py')],capture_output=True,text=True)
    if p.returncode:
        time.sleep(2);continue
    rows=list(csv.DictReader((R/'results.csv').open(encoding='utf-8-sig')))
    counts=collections.Counter(r['status'] for r in rows)
    now=dict(time=int(time.time()),counts=dict(counts),responses=sum(int(r['model_responses']) for r in rows),success=sum(r['score']=='1' for r in rows))
    key=(tuple(sorted(counts.items())),now['success'],now['time']//60)
    if old!=key:
        print(json.dumps(now),flush=True);old=key
    if counts['scored']+counts['engineering']==106 and all(r['status']=='scored' or r.get('retry_status') in ('scored','engineering') for r in rows):break
    time.sleep(10)
