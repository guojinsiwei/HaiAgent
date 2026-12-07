"""Read-only audit of the complete v0.5 cohort; no provider or task execution."""
from pathlib import Path
import base64,collections,gzip,json,shlex,subprocess
R=Path(__file__).resolve().parent
roots=['/mnt/data3/surf3/t-hld-v05-matched15-20261201','/mnt/data3/surf3/t-hld-v05-extra15-20261201']
code=r'''
from pathlib import Path
import collections,gzip,base64,hashlib,json
def lines(p):
 return [json.loads(s) for s in p.read_text().splitlines() if s.strip()] if p.exists() else []
out=[];progress=[]
for root in ROOTS:
 r=Path(root);progress.append(dict(root=root,progress=json.loads((r/'progress.json').read_text()),finished=(r/'finished.json').exists()))
 for p in sorted((r/'state').glob('*.json')):
  s=json.loads(p.read_text());task=s['task'];ds=list((r/'jobs'/('thld-'+task)).glob('*/agent/thld'))
  row=dict(root=root,task=task,state=s,model_started=bool(ds));out.append(row)
  if not ds:continue
  d=ds[0];result=json.loads((d/'result.json').read_text()) if (d/'result.json').exists() else {}
  requests=[e for e in lines(d/'requests.jsonl') if e.get('event')=='settled'];events=lines(d/'events.jsonl')
  sessions=list((d/'sessions').rglob('session.v4.jsonl'));native=lines(sessions[0]) if sessions else []
  ends=[e for e in native if e.get('type')=='compaction/end']
  row.update(method_status=result.get('status'),stop_reason=result.get('stopReason'),usage=result.get('usage'),
   requests_by_role=dict(collections.Counter(e.get('role') for e in requests)),
   tokens_by_role=dict(collections.Counter({role:sum(e.get('tokens',0) for e in requests if e.get('role')==role) for role in {e.get('role') for e in requests}})),
   compaction_ends=ends,compaction_started=sum(e.get('type')=='compaction/start' for e in native),
   role_results=[e for e in events if e.get('type') in ['role_result','submission','verification_requested']],
   events_sha256=hashlib.sha256((d/'events.jsonl').read_bytes()).hexdigest(),
   session_sha256=hashlib.sha256(sessions[0].read_bytes()).hexdigest() if sessions else None)
  trial=d.parents[1];vp=trial/'verifier'/'test-stdout.txt'
  row['verifier_tail']=vp.read_text(errors='replace')[-5000:] if vp.exists() else None
print(base64.b64encode(gzip.compress(json.dumps(dict(rows=out,progress=progress)).encode())).decode())
'''
args=['docker','run','--rm','--network','none','--entrypoint','python3']
for root in roots:args+=['--mount',f'type=bind,src={root},dst={root},readonly']
args+=['alexgshaw/qemu-alpine-ssh:20251031','-c','ROOTS='+repr(roots)+'\n'+code]
p=subprocess.run(['ssh','-T','-o','BatchMode=yes','surf3-new',shlex.join(args)],capture_output=True,text=True,timeout=120)
if p.returncode:raise RuntimeError(p.stderr[-1500:])
data=json.loads(gzip.decompress(base64.b64decode(p.stdout)))
(R/'cohort.json').write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(dict(records=len(data['rows']),requests=sum(x.get('usage',{}).get('requests',0) for x in data['rows']),finished=[x['finished'] for x in data['progress']]),ensure_ascii=False))
