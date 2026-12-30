from pathlib import Path as P
from collections import Counter
import json,statistics
def read(f):return json.loads(f.read_bytes())
def table(b,match,a):
 summaries=[];version=Counter();errs=Counter();events=Counter()
 for f in b.glob('runs/*/*/'+a+'/attempt-01/physical.jsonl'):
  d=f.parent;tag=d.parts[-4]
  if tag not in match or int(d.parts[-3])>5:continue
  rows=[json.loads(line) for line in f.read_bytes().splitlines()]
  rows=[r for r in rows if r['role']=='solver' and r['event'] in ('error','ok') and r['posted']]
  if not rows:continue
  version.update({(rows[0]['temperature'],rows[0].get('returned'),rows[0].get('fingerprint')):1})
  calls=sum(len(r.get('toolnames') or [])for r in rows[:10])
  events.update(r['event']for r in rows[:10])
  errs.update(r.get('error')for r in rows[:10]if r['event']=='error')
  finished=(d/'solved.json').exists()
  same=finished and not read(d/'solved.json')['changed']
  quick=finished and len(rows)<=10 and rows[-1]['event']=='ok' and rows[-1].get('finish_reason')=='stop'
  summaries.append((len(rows),calls,any(r['event']=='error' for r in rows[:10]),quick,same and quick))
 if not summaries:return
 print(a,len(summaries),version,'calls <=10 median',statistics.median(r[1]for r in summaries),'initial<=10 issues,early stop,same+early',[sum(r[k] for r in summaries)for k in (2,3,4)],'raw',events,errs)
t=P('../dsh-v4-temp75-official-20261223');p=read(t/'design.json')
match={x['id']for x in p['points']}
print(match)
for a in p['arms']:table(t,match,a)
for a in ['high','delta_v4','rb']:table(P('.'),match,a)
