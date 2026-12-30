from common import *
sys.path.insert(0,str(D))
def check():
 assert e.free() and not any((D/n).exists() for n in ['STOP','USER-STOP','HOLD','DRAIN','PAID_START_HOLD'])
def save(f,x):
 with f.open('x') as h:json.dump(x,h,ensure_ascii=False)
import socketserver,http.server,threading,tempfile,types,contextlib,shutil,traceback,uuid,time,fcntl,concurrent.futures
native=e.engine.make
policy={'workflow':None}
def init():
 global rows
 check()
 prior=D.parent/'base-sol7-20261225'
 plan=read(prior/'plan.json')
 assert plan['config']==e.cfg and plan['method']=='base'
 assert all(sha(D/f)==plan['pins'][f] for f in ['loader.mjs','common.py','check.mjs'])
 first=set(plan['tasks'])|set(read(D.parent/'base-sol18-20261225/plan.json')['tasks'])
 assert first==set(tasks())
 Q=D.parent/'dv5-pair25-20261219'
 target=D.parent/'dv4-original-25-20261219/live'
 source='d5ce0fbb36ecb30ca80ad7aeb4898f49b24fa48ef5f8e7b8ddc647594f1a0fea'
 cfg=read(target/'checked.json')['configuration']
 assert all(cfg[k]==e.cfg[k] for k in ('model','worker','effort','limit_cny','max_tools','max_requests','wall','pro_wall','exclude_queue','api_slots'))
 selection={}
 for f in sorted((target/'plans').glob('*.json')):
  spec=read(f)
  assert all(sha(P(k))==v for k,v in spec['proof'].items())
  for r in spec['rows']:selection[r['id']]=r
 evidence={}
 for root in (target,D.parent/'dv4-original-retry6-20261219/live'):
  for f in root.glob('runs/*/outcome.json'):
   x=read(f)
   if x['status']!='scored':continue
   a=f.parent/'parent/audit';t=x['task']
   assert t not in evidence and read(f.parent/'assignment.json')['row']==selection[t]
   assert read(a/'pair-identity.json')['source']==source and read(a/'official.json')['score']==x['score']
   assert x['versions'] and all(v['returned']==v['requested']==e.cfg['model'] and v['endpoint']==e.gate.ENDPOINT for v in x['versions'])
   evidence[t]=str(f)
 assert len(selection)==25 and set(selection)==set(evidence) and first.isdisjoint(selection)
 groups=collections.defaultdict(list)
 for r in selection.values():groups[r['benchmark']].append(r)
 rows={g[i]['id']:g[i] for i in range(5)for g in groups.values()}
 assert len(rows)==25
 print('verified',len(rows),flush=True)
 e.runtime()
 sys.path.insert(0,str(Q))
 import types as ty
 spec=importlib.util.spec_from_file_location('sv5_catalog',target.parent/'coredata.py')
 cat=importlib.util.module_from_spec(spec)
 saved=dict(sys.modules);paths=sys.path[:]
 prep=ty.ModuleType('prepare')
 for k in ('P','H','B','F','L','O','V','sha','digest','read','dump'):setattr(prep,k,getattr(e,k))
 prep.Q=Q
 sys.modules['prepare']=prep
 try:spec.loader.exec_module(cat)
 finally:
  sys.path[:]=paths
  sys.modules['prepare']=saved['prepare']
 assert cat.swe is e.swe
 rows={k:r for k,r in rows.items() if r['benchmark']=='sweverified'}
 assert len(rows)==5 and all(rows[r['id']]==r for r in cat.svrows())
 e.five.rows.update(rows)
 modules={'sweverified':e.swe,**{b:importlib.import_module(m+'.adapter') for b,m in [('tb21','tbnew'),('swepro','pronew'),('longcli','longnew')]}}
 assert all(P(modules[k].__file__).is_relative_to(Q) for k in ('tb21','swepro','longcli'))
 e.five.module=modules.__getitem__
 def make(row,arm,exp,policy,prefix=None):
  assert not prefix and arm=='parent'
  return dict(native(row,arm,exp,policy),source=sha(D/'loader.mjs'))
 e.engine.make=make;e.engine.invoke=invoke
def sh(*args):
 return subprocess.check_output(['docker',*args],timeout=80).decode().strip()
@contextlib.contextmanager
def box(spec,job,audit,broker):
 name='base-'+uuid.uuid4().hex[:15]
 app=job['benchmark']=='appworld'
 args=spec['dockerArgs'].copy();i=args.index('--network')+1
 assert args[i]=='none' or (app and sh('network','inspect','--format','{{.Internal}}',args[i])=='true')
 masks=[]
 for p in (['/usr/local/lib/python3.12/site-packages/appworld'] if app else ['/opt/miniconda3/pkgs'] if job['benchmark'].startswith('swe') else []):
  masks+=['--tmpfs',p+':ro,noexec,nosuid,nodev,size=1m']
 root=spec['workspace']
 class Handler(http.server.BaseHTTPRequestHandler):
  def log_message(self,*args):pass
  def do_POST(self):
   try:
    size=int(self.headers['Content-Length']);assert 0<size<2000000 and self.path=='/command'
    a=json.loads(self.rfile.read(size));cmd=a['command'];assert isinstance(cmd,str)
    cwd=os.path.normpath(os.path.join(root,a.get('workdir') or a.get('cwd') or '.'))
    if not (cwd==root or cwd.startswith(root+'/')):cwd=root
    sec=max(1,min(120,int(a.get('timeoutMs') or 120000)//1000))
    cp=subprocess.run(['docker','exec','-w',cwd,name,'timeout','-k','2',str(sec),'/bin/bash','-c',cmd],capture_output=True,timeout=sec+10)
    def out(b):return dict(text=b[:64000].decode(errors='replace'),truncated=len(b)>64000)
    with (audit/'shell.jsonl').open('a') as f:print(json.dumps(dict(time=time.time(),digest=e.digest(cmd),rc=cp.returncode)),file=f)
    data=json.dumps(dict(kind="foreground",stdout=out(cp.stdout),stderr=out(cp.stderr),exitCode=cp.returncode,signal=None,timedOut=cp.returncode==124,aborted=False,timeoutMs=sec*1000)).encode()
    self.send_response(200);self.end_headers();self.wfile.write(data)
   except Exception:
    traceback.print_exc();self.send_error(500)
 sh('run','-d','--init','--rm','--name',name,*args,*masks,*e.host.bind(e.launch.ASSETS/'node','/opt/node'),*e.host.bind(H/'python','/opt/kz-python'),'-e','PATH=/opt/node/bin:/opt/miniconda3/envs/testbed/bin:/opt/miniconda3/bin:/usr/local/bin:/usr/bin:/bin','--entrypoint','/bin/bash',spec['image'],'-c','exec sleep 9000')
 try:
  sh('exec',name,'bash','-c','set -e; command -v timeout; for p in /audit /run/evo /opt/delta2_evo /base /tests /solution /appworld/data/tasks /var/run/docker.sock; do if test -e "$p"; then echo "$p" >&2; exit 1;fi;done')
  save(audit/'isolation.json',dict(image=spec['image'],network=args[i],masked=masks,verified=True))
  args[i]='none'
  with socketserver.UnixStreamServer(str(broker/'broker.sock'),Handler) as srv:
   th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
   try:yield dict(spec,dockerArgs=[*args,*masks,*e.host.bind(broker,'/base'),*e.host.bind(H/'python','/opt/kz-python')])
   finally:srv.shutdown();th.join()
 finally:sh('stop','-t','1',name)
def invoke(job,spec,audit,parent=None,test_gate=None,offline=False):
 check();assert parent is None and test_gate is None
 with tempfile.TemporaryDirectory(dir=D) as dn,tempfile.TemporaryDirectory(dir='/tmp') as bn:
  tmp=P(dn);broker=P(bn)
  mounts=e.engine.prepare_files(dict(job,source=e.N),tmp)
  shutil.copyfile(D/'loader.mjs',tmp/'host/pair-loader.mjs')
  tr=tmp/'host/transport.mjs';s=tr.read_text();needle='const guardedFetch=(url,init)=>{'
  assert s.count(needle)==1
  tr.write_text("import * as rbfs from 'node:fs';\n"+s.replace(needle,needle+"""
    if(typeof init.body!=='string'||init.body.includes('Below are some memory items that I accumulated')||init.body.includes('recuris_verify')||init.body.includes('kz_history'))throw Error('Unexpected agent context');
    if(!rbfs.existsSync('/audit/plain.json'))rbfs.writeFileSync('/audit/plain.json',JSON.stringify({memory:false,firstBytes:init.body.length}),{flag:'wx'});
  """))
  def bind(src,dst,read_only=True):return e.host.bind(mounts.get(src,src),dst,read_only)
  orig=e.launch.solve
  run=types.FunctionType(orig.__code__,dict(orig.__globals__,bind=bind,reviewer=lambda *a:contextlib.nullcontext()),orig.__name__,orig.__defaults__)
  run.__kwdefaults__=orig.__kwdefaults__
  with box(spec,job,audit,broker) as ctl:run(job=job,spec=ctl,directory=audit,evo_policy=tmp/'policy.json',offline=offline)
 assert read(audit/'plain.json')['memory'] is False
 if not offline:subprocess.run([str(L/'assets/node/bin/node'),str(D/'check.mjs'),str(audit)],check=True,timeout=90)
 return True
def smoke(r):
 job=e.engine.make(r,'parent',e.digest(['base',r['id']]),policy)
 d=D/'offline'/uuid.uuid4().hex;d.mkdir(parents=True);print('test',r['id'],d)
 with tempfile.TemporaryDirectory(dir=D) as dn:
  w=P(dn);(w/'EVO_TASK.md').write_text('Offline smoke test. Reply OK.')
  e.host.invoke(lambda spec:invoke(job,spec,d,offline=True),job,r['image_id'],['--network','none',*e.host.bind(w,r['workdir'],False)],r['workdir'])
 assert not any(x['event'] in ('headers','settled') for x in e.engine.lines(d/'host-ledger.jsonl'))
 print('pass',r['id'])

def run(r):
 check()
 exp=e.digest([D.name,r['id']]);folder=D/'runs'/exp[:20];folder.mkdir()
 save(folder/'assignment.json',dict(task=r['id'],experiment=exp,method='base'))
 try:
  result=e.engine.solve(r,'parent',exp,policy,folder)
  save(folder/'outcome.json',dict(task=r['id'],status='scored',**result))
 except Exception:
  (folder/'error.txt').write_text(traceback.format_exc())
  print('FAULT',r['id'],flush=True)
if __name__=='__main__':
 os.umask(0o077)
 lock=(D/'run.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 assert not (D/'plan.json').exists()
 init()
 for i in range(4):
  try:
   proof=e.route();break
  except OSError:
   if i==3:raise
   time.sleep(3)
 assert proof['peer']=='offline-peer-10.invalid' and proof['fallback'] is False
 (D/'offline').mkdir(exist_ok=True)
 with concurrent.futures.ThreadPoolExecutor(5)as pool:list(pool.map(smoke,rows.values()))
 check()
 (D/'runs').mkdir()
 save(D/'plan.json',dict(tasks=list(rows),method='base',workers=8,prior="dv4-original-25-20261219+retry6",config=e.cfg,proof=proof,pid=os.getpid(),pins={f:sha(D/f)for f in ['runner.py','common.py','loader.mjs','check.mjs']}))
 original=D.parent/'base-v4-second25-20261225'
 prev=D.parent/'base-sol18-20261225'
 pending=dict(rows)
 with concurrent.futures.ThreadPoolExecutor(5) as pool:
  active=[]
  while pending:
   check()
   active=[x for x in active if not x.done()]
   for k in list(pending):
    o=original/'runs'/e.digest([original.name,k])[:20]
    if (o/'outcome.json').exists():
     pending.pop(k);continue
    if not (o/'error.txt').exists():continue
    assert 'unregistered SWE task' in (o/'error.txt').read_text()
    a=o/'parent/audit'
    assert not (a/'official.json').exists() and not (a/'provider-events.jsonl').exists()
    remaining=sum(n-len(list(d.glob('runs/*/outcome.json')))-len(list(d.glob('runs/*/error.txt')))for n,d in [(18,prev),(25,original)])
    if len(active)+remaining>=8:break
    proof=e.route()
    assert proof['peer']=='offline-peer-10.invalid' and proof['fallback'] is False
    active.append(pool.submit(run,pending.pop(k)))
   if pending:time.sleep(5)
  for x in active:x.result()
 print('END',time.time())
