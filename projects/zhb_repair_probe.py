from pathlib import Path
import json,os
b=Path('/data/share/lizh639');r=b/'zh-b-fullgraph-reset-20261112/B/osworld_verified';w=b/'server-experiment-patrol-20261110'
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
print('ROOT_FILES',[p.name for p in r.parent.parent.iterdir()]);print('LANE_FILES',[p.name for p in r.iterdir()]);print('WORK_FILES',[p.name for p in w.iterdir() if any(s in p.name for s in ['zh','resume'])])
p=read(r/'progress.json');print('PROGRESS',json.dumps({k:v for k,v in p.items() if k not in ['results','updates']},ensure_ascii=False))
for d in [r,r.parent,r.parent.parent]:
 for q in d.glob('*.json'):
  if any(s in q.name.lower() for s in ['hold','stop','activation','launch','authorization','resume']):print('MARKER',q,json.dumps(read(q),ensure_ascii=False)[:6000])
for x in p.get('results',[])[-8:]:print('RECENT_RESULT',json.dumps(x,ensure_ascii=False))
for case in sorted((r/'cases/evolution').iterdir(),key=lambda p:p.stat().st_mtime,reverse=True)[:8]:
 ep=case/'episode';res=read(ep/'result.json')
 if '502' not in str(res):continue
 print('FAILED_CASE',case)
 for name in ['result.json','status.json','non_model_stop.json','container.json','container-intent.json','adapter-close-error.json','sandbox-cleanup.json']:
  if (ep/name).exists():print('CASE_FILE',name,(ep/name).read_text()[:9000])
 for name in ['cost-ledger.jsonl','transport-events.jsonl','agent.jsonl']:
  if (ep/name).exists():print('CASE_TAIL',name,'\n'.join((ep/name).read_text().splitlines()[-8:])[:15000])
for q in w.glob('zh-b*'):
 if q.is_dir():print('MAINT_DIR',q,[p.name for p in q.iterdir()][:35])
for p in Path('/proc').glob('[0-9]*'):
 try:
  if p.stat().st_uid!=os.getuid():continue
  s=(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')
  if any(x in s for x in ['zh-b-fullgraph-reset','zh_pair_maintenance','zh-b-recovery','zh_b']):print('PROCESS',p.name,s[:1000])
 except:pass
