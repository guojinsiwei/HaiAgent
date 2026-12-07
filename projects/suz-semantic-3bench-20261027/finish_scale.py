"""Resume increased capacity after fresh zero-model readiness checks."""
import json,os,signal,sys,time,hashlib,shutil
from pathlib import Path
R=Path(__file__).resolve().parent;sys.path.insert(0,str(R))
from release_gate import verify
from dispatch import process_identity
from run_job import output
def read(p):return json.loads(p.read_text())
def save(p,v):
 t=p.with_suffix('.finish.tmp');t.write_text(json.dumps(v,indent=2));t.replace(p)
v=verify();s=read(R/'status.json');pid=s['pid']
assert process_identity(pid) and str(R/'dispatch.py') in process_identity(pid)['command']
assert Path('/proc',str(pid),'stat').read_text().rsplit(')',1)[1].split()[0]=='T'
for b in ['osworld','androidworld']:
 g=read(R/'gates'/(b+'.json'));assert g['passed'] and g['release_sha256']==v['release_sha256']
 text=(R/('scale24-preflight-'+b+'.log')).read_text()
 assert '"preflight": true, "passed": true' in text,(b,text[-700:])
history=R/'deployment-history'/('scale24-readiness-'+str(time.time_ns()));history.mkdir()
q=read(R/'queue-state.json');save(history/'queue-state.json',q);jobs=read(R/'jobs.json');reset=[]
# Workers blocked before output creation made no model calls and can be queued cleanly.
for i in list(q['started']):
 log=R/'logs'/(str(i)+'.log');j=jobs[i];p=output(j)
 if j['benchmark'] not in ['osworld','androidworld'] or not log.exists():continue
 if p.exists() and any(x.name!='worker.lock' or x.stat().st_size!=0 for x in p.iterdir()):continue
 text=log.read_text()
 if not any(x in text for x in ['no matching zero-inference readiness receipt','New campaign preflight is absent or stale']):continue
 for a in s['active']:
  if a['job']==i:assert not process_identity(a['pid'])
 shutil.copy2(log,history/log.name)
 if p.exists():p.rename(history/('empty-output-'+str(i)))
 for key in ['started','done','failed']:q[key]=[x for x in q[key] if x!=i]
 reset.append(i)
save(R/'queue-state.json',q)
# The stopped process retains its in-memory queue. Replace only that dispatcher.
active=[a for a in s['active'] if a['job'] not in reset]
save(R/'adoption.json',dict(active=active))
os.kill(pid,signal.SIGTERM);os.kill(pid,signal.SIGCONT)
for _ in range(50):
 if not process_identity(pid):break
 time.sleep(.1)
assert not process_identity(pid)
import subprocess
python=R.parent/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
with (R/'queue.log').open('a') as f:
 child=subprocess.Popen([str(python),'-u',str(R/'dispatch.py')],cwd=R,stdout=f,stderr=f,start_new_session=True)
receipt=dict(time=time.time(),reset_no_call_jobs=reset,adopted=len(active),dispatcher=child.pid,worker_signals=0,history=str(history))
save(R/'scale24-readiness-receipt.json',receipt);print(json.dumps(receipt))
