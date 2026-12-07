from pathlib import Path
import json,os,time,hashlib,sqlite3
w=Path('/data/share/lizh639/server-experiment-patrol-20261110');r=w/'zhb-http-repair-20261112';lane=w.parent/'zh-b-fullgraph-reset-20261112/B/osworld_verified'
def read(p):
 try:return json.loads(p.read_text())
 except:return {}
def ident(pid):
 p=Path('/proc',str(pid))
 try:
  s=(p/'stat').read_text().rsplit(')',1)[1].split();return {'pid':pid,'state':s[0],'start':s[19],'argv':(p/'cmdline').read_bytes().replace(b'\0',b' ').decode(errors='replace')[:600]}
 except:return None
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
p=read(lane/'progress.json');shadow=read(r/'SHADOW-VERIFY.json');report={'at':time.time(),'progress':{k:p.get(k) for k in ['at','state','phase','valid','successes','remaining','blocked','pending_learning','version_id']},'coordinator':ident(p.get('pid')),'active':[],'updates':len(p.get('updates',[]))}
for x in p.get('active',[]):
 ep=Path(x['case'])/'episode';resp=ep/'model-responses.jsonl';led=ep/'cost-ledger.jsonl';rows=[]
 if led.exists():
  for s in led.read_text().splitlines():
   try:rows.append(json.loads(s))
   except:pass
 report['active'].append({**x,'identity':ident(x['pid']),'status':read(ep/'status.json'),'model_responses':sum(1 for _ in resp.open()) if resp.exists() else 0,'settled_calls':sum(x.get('status')=='settled' for x in rows),'last_response_at':resp.stat().st_mtime if resp.exists() else None,'result':read(ep/'result.json')})
report['immutable_failed_case_and_inputs']={k:sha(Path(k))==v for k,v in shadow['protected_hashes'].items() if not k.endswith('/progress.json') and '/registry/' not in k}
db=w.parent/'jz-live-validation-20261104/osworld-six-glm-20261107/budget.sqlite'
with sqlite3.connect(db.as_uri()+'?mode=ro',uri=True) as c:report['original_unknown_call']=c.execute('select status,charge from calls where id=?',('34dd70ce-d532-426b-a3bc-3a88b3b29694',)).fetchone()
report['A_stop_retained']=(w.parent/'zh-fullgraph-paired-20261111/A/USER-STOP.json').exists();report['B_web_stop_retained']=(lane.parent/'webarena_verified/USER-STOP.json').exists();report['source_lock']=sha(w.parent/'zh-fullgraph-paired-20261111/releases/v5-b-audit-20261112/source-lock.json')
print(json.dumps(report,ensure_ascii=False))
