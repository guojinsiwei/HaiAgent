"""Read current repaired campaign evidence without changing experiment state."""
import json
from pathlib import Path
from server_command import run

CODE = '''import pathlib,json,time,collections
base=pathlib.Path('/data/share/lizh639');output={'at':time.time(),'runs':{}}
for arm in ['v5','v6']:
 r=base/('sage-'+arm+'-guarded72-20261126');item={}
 for name in ['status.json','supervisor-status.json','stage-progress.json','training-coverage.json']:
  p=r/name
  if p.exists():item[name]=json.loads(p.read_text())
 workers=[]
 for p in (r/'workers').glob('*.json'):
  w=json.loads(p.read_text());d=r/w['out'];proc=pathlib.Path('/proc')/str(w['pid'])
  live=False;command=''
  try:
   fields=(proc/'stat').read_text().split();command=(proc/'cmdline').read_bytes().replace(b'\\0',b' ').decode()
   live=fields[21]==w['start'] and fields[2]!='Z' and str(r) in command
  except FileNotFoundError:pass
  events=[]
  if (d/'events.jsonl').exists():
   for line in (d/'events.jsonl').read_text().splitlines():
    try:events.append(json.loads(line))
    except ValueError:pass
  counts=collections.Counter(e.get('event') for e in events)
  grade=json.loads((d/'grade.json').read_text()) if (d/'grade.json').exists() else {}
  workers.append(dict(out=w['out'],pid=w['pid'],live=live,initial_png=(d/'initial.png').exists(),
    event_counts=dict(counts),grade_status=grade.get('status'),score=grade.get('score'),
    last_event=events[-1].get('event') if events else None,
    event_age=time.time()-(d/'events.jsonl').stat().st_mtime if events else None))
 item['workers']=workers
 item['coordinator_tail']=(r/'coordinator.log').read_text(errors='replace')[-1800:] if (r/'coordinator.log').exists() else ''
 output['runs'][arm]=item
print(json.dumps(output))
'''

if __name__ == '__main__':
    result = run(CODE, timeout=60)
    (Path(__file__).resolve().parents[1]/'runs/retrain72-20261126/LATEST.json').write_text(result,encoding='utf-8')
    print(result)
