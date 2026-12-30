from pathlib import Path as P
import sys,os,json,hashlib,importlib.util,types,contextlib,shutil,time,fcntl,traceback,tempfile
from concurrent.futures import ThreadPoolExecutor
D=P(__file__).resolve().parent
OLD=D.parent/'ead-v4-dsh-deepseek-25-20261220'
sys.path.insert(0,str(OLD))
import deep,gateway,bench25
deep.H=D;gateway.H=D
def held():return any((D/n).exists()for n in ('HOLD','STOP','USER-STOP','PAID_START_HOLD'))
deep.held=held;gateway.held=held
from deep import read,sha,serial,route,save,now
os.umask(0o077)
lock=(D/'run.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not held() and not (D/'campaign.json').exists()
old=read(OLD/'campaign.json')['plan']
GK=deep.C/'hard-fork-relay-20261224'
sys.path.insert(0,str(GK))
import relay_tb as relay
sys.path.pop(0)
cfg=dict(group=relay.GROUP,model=relay.MODEL,account_reasoning=False)
assert cfg['model']=='deepseek-v4.1-flash-1214' and cfg['group']=='DeepSeek \u5b98K'
def auth(group):
 assert group==relay.GROUP
 return relay._token()
def rates(settings):
 assert settings==cfg
 return relay.RATES
deep.token=auth
deep.pricing=gateway.pricing=rates
assert cfg['model']==old['cfg']['model']
probe=json.loads((D/'probe/physical.jsonl').read_text().splitlines()[-1])
assert probe['event']=='ok' and probe['group']==cfg['group'] and probe['returned']==cfg['model']
assert all(sha(P(p).read_bytes())==v for p,v in old['files'].items())
# Reuse the verified isolated shell boundary from the no-memory GPT control.
prior=D.parent/'base-sol7-20261225'
rows,evaluate,host,launch=bench25.prepare_bench()
assert rows==old['rows']
import socketserver,http.server,threading,uuid,subprocess
from types import SimpleNamespace
scope=dict(e=SimpleNamespace(host=host,launch=launch,digest=lambda s:sha(serial(s))),D=D,H=D.parent/'dr-five25-20261219',P=P,os=os,json=json,time=time,contextlib=contextlib,socketserver=socketserver,http=http,threading=threading,uuid=uuid,subprocess=subprocess,traceback=traceback,save=save)
source=(prior/'runner.py').read_text()
exec(source[source.index('def sh('):source.index('def invoke(')],scope)
iso=SimpleNamespace(box=scope['box'])
os.chdir(launch.ROOT)
profile=gateway.profile(cfg)
assert all(profile[k]==v for k,v in old['profile'].items() if k!='costPolicy')
assert profile['costPolicy']['limitCny']==50
proofconn,proof=route.connect();proofconn.close()
assert proof['peer']=='offline-peer-10.invalid' and proof['fallback'] is False
experiment=sha(serial([D.name,cfg,rows,profile,sha((D/'worker.mjs').read_bytes())]))
plan=dict(experiment=experiment,rows=rows,cfg=cfg,profile=profile,temperature=.3,workers=8,proof=proof,method='base',pins={f:sha((D/f).read_bytes())for f in ['run.py','worker.mjs','route.yml']})
def job(row,phase):
 return dict(id=sha(serial([experiment,row['id'],phase])),experiment=experiment,task=row['id'],arm='base',cfg=cfg,phase=phase,workspace=row['workdir'],benchmark=row['benchmark'],source=None,group=row['group'],split=row['split'],wall=3000 if row['benchmark']=='swepro'else 7200,prefix_seconds=0,prefix_requests=0,prefix_spent=0,prefix_tokens=0)
def invoke(j,a,spec,offline=False):
 assert not held()
 with tempfile.TemporaryDirectory(dir='/tmp')as bn:
  overrides={'/opt/delta2_evo/deployment/worker.mjs':D/'worker.mjs','/opt/delta2_evo/deployment/route.yml':D/'route.yml'}
  def bind(src,dst,read_only=True):return host.bind(overrides.get(dst,src),dst,read_only)
  orig=launch.solve
  run=types.FunctionType(orig.__code__,dict(orig.__globals__,bind=bind,gate=gateway.gate,reviewer=lambda *a:contextlib.nullcontext()),orig.__name__,orig.__defaults__)
  run.__kwdefaults__=orig.__kwdefaults__
  with iso.box(spec,j,a,P(bn))as ctl:run(job=j,spec=ctl,directory=a,evo_policy=None,offline=offline)
 ident=read(a/'identity.json')
 assert ident['arm']=='base' and ident['experiment']==experiment and 'config'not in ident and ident['worker']==plan['pins']['worker.mjs']
 assert ident['profile']==profile
 return True
def smoke(row):
 out=D/'offline'/row['task'];a=out/'audit';w=out/'work'
 a.mkdir(parents=True);w.mkdir()
 (w/'EVO_TASK.md').write_text('Use bash to run pwd, then reply OK.')
 j=job(row,'smoke')
 host.invoke(lambda spec:invoke(j,a,spec,True),j,row['image_id'],['--network','none',*host.bind(w,row['workdir'],False)],row['workdir'])
 ev=[json.loads(l)for l in (a/'dsh.jsonl').read_bytes().splitlines()]
 assert any(z['type']=='tool_result'and z['status']=='completed' and row['workdir']in str(z.get('result'))for z in ev)
 assert not (out/'physical.jsonl').exists()
 print('PASS',row['id'],flush=True)
with ThreadPoolExecutor(5)as pool:list(pool.map(smoke,{r['image_id']:r for r in rows}.values()))
assert not held()
save(D/'campaign.json',plan)
def work(row):
 if held():return
 j=job(row,'official');out=D/'runs'/j['id'][:20];a=out/'audit';a.mkdir(parents=True)
 save(out/'job.json',j)
 print('BEGIN',row['id'],flush=True)
 try:
  env=evaluate(j,a,out/'scratch',lambda spec:invoke(j,a,spec))
  score=read(a/'official.json');meter=read(out/'meter.json')
  ev=[json.loads(l)for l in (out/'physical.jsonl').read_bytes().splitlines()]
  starts=[z for z in ev if z['event']=='start'];ok=[z for z in ev if z['event']=='ok']
  assert len(ok)==meter['logical'] and not meter['failed'] and all(z['role']=='solver' and z['temperature']==.3 and z['returned']==cfg['model']for z in ok)
  save(out/'outcome.json',dict(status='scored',task=row['id'],score=score['score'],tokens=sum(z.get('tokens',0)for z in ok),requests=len(starts),versions=list({str([z['requested'],z['returned'],z['version'],z['snapshot'],z['fingerprint']])for z in ok})))
  print('SCORE',row['id'],score['score'],flush=True)
 except Exception:
  (out/'error.txt').write_text(traceback.format_exc());print('FAULT',row['id'],flush=True)
with ThreadPoolExecutor(8)as pool:list(pool.map(work,rows))
print('END',now(),flush=True)

