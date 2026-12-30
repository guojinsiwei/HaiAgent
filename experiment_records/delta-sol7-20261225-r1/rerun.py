from pathlib import Path as P
import sys,os,json,time,traceback,importlib,fcntl
from concurrent.futures import ThreadPoolExecutor
D=P(__file__).resolve().parent
H=D.parent/'dr-five25-20261219'
sys.path.insert(0,str(H))
import environment as e
import queue_pair as q
L=e.L
read=e.read
os.umask(0o077)
lock=(D/'launch.lock').open('a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def save(p,z):
 with p.open('x') as f:json.dump(z,f)
def check():
 assert e.free() and not any((D/n).exists() for n in ('STOP','HOLD','USER-STOP','PAID_START_HOLD'))
check()
assert not (D/'launched.json').exists()
e.runtime()
z=read(L/'checked.json')
assert z['configuration']==e.cfg and z['files']==q.verify_common()
base=read(D.parent/'base-sol7-20261225/plan.json')
assert base['config']==e.cfg and len(set(base['tasks']))==7
native_mount=e.mount
def isolated_mount(spec):
 spec=native_mount(spec)
 domain=spec['environment']['DELTA2_TASK_ID'].split(':',1)[0]
 assert domain in ('appworld','longcli','tb21','sweverified')
 mask={'appworld':'/usr/local/lib/python3.12/site-packages/appworld','sweverified':'/opt/miniconda3/pkgs'}.get(domain)
 if mask:spec=dict(spec,dockerArgs=[*spec['dockerArgs'],'--tmpfs',mask+':ro,noexec,nosuid,nodev,size=1m'])
 return spec
e.mount=isolated_mount
jobs=[]
for f in sorted((L/'plans').glob('*.json')):
 b=f.stem
 plan=read(f)
 assert all(e.sha(P(p))==val for p,val in plan['proof'].items())
 if b in q.MODULES:q.loaded[b]=importlib.import_module(q.MODULES[b])
 if b=='sweverified':q.loaded[b]=e.swe
 for old in plan['jobs']:
  if old['label']!='delta':continue
  row=old['row'];a=L/'runs'/old['job']/'parent/audit'
  if row['id'] not in base['tasks']:continue
  assert read(a.parent.parent/'outcome.json')['score']==read(a/'official.json')['score']
  ident=read(a/'pair-identity.json')
  assert ident['source']==e.N and ident['loader']==e.sha(L/'native-loader.mjs')
  assert all(x['requested']==x['returned']==e.cfg['model']=='gpt-6.2-sol' and x['endpoint']==e.gate.ENDPOINT for x in read(a/'pair-transport.json')['versions'])
  e.five.rows[row['id']]=row
  c=e.case(row,'delta',D.name)
  j=e.engine.make(row,'parent',c['experiment'],c['policy'])
  prev=read(a.parent/'job.json')
  assert all(j[k]==prev[k] for k in j if k not in ('id','experiment'))
  assert all(j['prefix_'+k]==0 for k in e.engine.EMPTY)
  jobs.append(dict(c,original=old['job']))
assert len(jobs)==len(e.five.rows)==7 and set(e.five.rows)==set(base['tasks'])
with ThreadPoolExecutor(4) as pool:list(pool.map(q.verify_image,[c['row']for c in jobs]))
print('images verified',flush=True)
for i in range(4):
 try:
  proof=e.route()
  break
 except OSError:
  if i==3:raise
  time.sleep(4)
assert proof['peer']==base['proof']['peer']==read(L/'last-route.json')['peer']=='offline-peer-10.invalid' and proof['fallback'] is False
check()
save(D/'launched.json',dict(jobs=jobs,config=e.cfg,proof=proof,pid=os.getpid(),start=time.time(),pins=z['files']))
def run(c):
 check()
 t=c['row']['id'];root=D/c['job'];root.mkdir()
 save(root/'assignment.json',c)
 try:
  r=e.engine.solve(c['row'],'parent',c['experiment'],c['policy'],root)
  a=root/'parent/audit';ident=read(a/'pair-identity.json')
  prev=read(L/'runs'/c['original']/'parent/audit/pair-identity.json')
  assert all(ident[k]==prev[k] for k in ('route','loader','source','roleConfig','plannerProtocol','policyId','files','guard','stream','transport','reviewer'))
  assert all(x['requested']==x['returned']==e.cfg['model'] and x['endpoint']==e.gate.ENDPOINT for x in r['versions'])
  save(root/'outcome.json',dict(r,status='scored',task=t))
 except Exception:
  (root/'error.txt').write_text(traceback.format_exc());print('FAULT',t,flush=True)
with ThreadPoolExecutor(e.cfg['per_arm']) as pool:list(pool.map(run,jobs))
print('END',time.time())
