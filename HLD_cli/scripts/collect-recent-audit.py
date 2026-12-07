"""Read-only archive of all Dec 1-2 HLD trials, preflights and matched V7 references."""
from pathlib import Path
import base64, hashlib, io, json, subprocess, tarfile

HERE = Path(__file__).resolve().parents[1]
OUT = HERE / 'verification/recent-trajectory-audit-20261202'
OUT.mkdir(parents=True, exist_ok=True)
matched = json.loads((HERE / 'verification/v7-v8-matched8-20261202.json').read_text(encoding='utf-8'))
references = [p['v7']['trial'] for p in matched['pairs']]
REMOTE = r'''
from pathlib import Path
from datetime import datetime, timezone
import base64,hashlib,io,json,tarfile
home=Path('/mnt/sdb/home/lizh639')
roots=sorted(home.glob('tb2-hld-*-2026120*'))
files={};trials=[];campaigns=[]
def add(p):
 if p.is_file():
  assert p.is_relative_to(home)
  files[str(p.relative_to(home))]=p.read_bytes()
def collect_trial(p,kind,campaign,row=None):
 if not p.exists():
  trials.append({'trial':str(p),'kind':kind,'campaign':campaign,'missing':True});return
 task=p.name.split('__')[0]
 entry={'trial':str(p),'relative':str(p.relative_to(home)),'kind':kind,'campaign':campaign,'task':task,'row':row}
 trials.append(entry)
 for name in ['result.json','exception.txt','trial.log']:
  add(p/name)
 for name in ['reward.txt','reward.json','ctrf.json','test-stdout.txt','test-stderr.txt']:
  add(p/'verifier'/name)
 live=p/'agent/live'
 for name in ['shared-state.json','shared.jsonl','route.jsonl','provider-events.jsonl','provider-state.json',
              'provider-stop.json','budget-stop.json','wall-limit.json','agent-exit.json','algorithm-identity.json',
              'dsh.jsonl','dsh.stderr.log']:
  add(live/name)
 for f in (live/'kz').glob('*'):
  if f.suffix in ['.json','.jsonl']:add(f)
 # Old reference batches can use the same receipt directory; inventory records absences.
 entry['event_files']=[str(f.relative_to(home)) for f in (live/'kz').glob('*.jsonl')]
 entry['dsh_exists']=(live/'dsh.jsonl').exists()
for root in roots:
 hp=root/'health.json';h=json.loads(hp.read_text()) if hp.exists() else {}
 campaigns.append({'root':str(root),'state':h.get('state'),'active':h.get('active'),'rows':len(h.get('rows',[]))})
 for name in ['health.json','selection.json','budget-profile.json','algorithm-source-lock.json','experiment.json']:
  add(root/name)
 bytrial={str(r.get('result',{}).get('trial')):r for r in h.get('rows',[])}
 for kind in ['jobs','preflight']:
  parent=root/kind
  if not parent.exists():continue
  for job in sorted(parent.iterdir()):
   if not job.is_dir():continue
   for p in sorted(job.iterdir()):
    if p.is_dir() and '__' in p.name:collect_trial(p,kind,root.name,bytrial.get(str(p)))
 for p in root.glob('maintenance/feal-regrade*/*'):
  if p.is_file() and p.suffix in ['.json','.txt','.log'] and p.name!='worker.log':add(p)
for p in REFERENCES:collect_trial(Path(p),'historical_reference',Path(p).parts[5])
manifest={'generated_utc':datetime.now(timezone.utc).isoformat(),'remote_home':str(home),
 'scope':'All HLD campaigns dated 2026-12-01/02 on 236, every jobs/preflight trial, plus eight matched V7 references.',
 'campaigns':campaigns,'trials':trials,'files':[{'path':p,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()} for p,b in sorted(files.items())]}
files['manifest.json']=json.dumps(manifest,ensure_ascii=False,indent=2).encode()
buf=io.BytesIO()
with tarfile.open(fileobj=buf,mode='w:gz') as tar:
 for name,b in files.items():
  info=tarfile.TarInfo(name);info.size=len(b);tar.addfile(info,io.BytesIO(b))
print(base64.b64encode(buf.getvalue()).decode())
'''
code = 'REFERENCES='+repr(references)+'\n'+REMOTE
cmd = "python3 -c \"import base64;exec(base64.b64decode('"+base64.b64encode(code.encode()).decode()+"'))\""
r = subprocess.run(['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=12','-i',
 'C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236',cmd],capture_output=True,timeout=180)
if r.returncode:raise RuntimeError(r.stderr.decode(errors='replace')[-1500:])
data=base64.b64decode(r.stdout)
(OUT/'source-receipts.tar.gz').write_bytes(data)
with tarfile.open(fileobj=io.BytesIO(data),mode='r:gz') as tar:tar.extractall(OUT/'corpus',filter='data')
manifest=json.loads((OUT/'corpus/manifest.json').read_text(encoding='utf-8'))
print(json.dumps({'archive_bytes':len(data),'source_bytes':sum(x['bytes'] for x in manifest['files']),
 'files':len(manifest['files']),'trials':len(manifest['trials']),
 'kinds':{k:sum(t['kind']==k for t in manifest['trials']) for k in ['jobs','preflight','historical_reference']},
 'missing_event_trials':[t['trial'] for t in manifest['trials'] if not t.get('event_files')]}))
