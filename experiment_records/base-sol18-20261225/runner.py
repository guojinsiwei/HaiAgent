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
 allrows=tasks()
 prior=D.parent/'base-sol7-20261225'
 plan=read(prior/'plan.json')
 assert plan['config']==e.cfg and plan['method']=='base'
 assert all(sha(prior/f)==v for f,v in plan['pins'].items())
 assert all(sha(D/f)==plan['pins'][f] for f in ['loader.mjs','common.py','check.mjs'])
 assert all(sha(P(k))==v for k,v in read(L/'checked.json')['files'].items())
 done={}
 for r in prior.glob('runs/*'):
  o=read(r/'outcome.json');a=r/'parent/audit';t=o['task']
  assert t not in done and o['status']=='scored' and o['score']==read(a/'official.json')['score']
  assert read(a/'isolation.json')['image']==allrows[t]['image_id']
  assert read(a/'pair-identity.json')['method']=='base' and o['versions'] and all(v['requested']==v['returned']==e.cfg['model'] for v in o['versions'])
  done[t]=str(r)
 assert set(done)==set(plan['tasks']) and len(done)==7
 groups=collections.defaultdict(list)
 for t,r in allrows.items():
  if t not in done:groups[r['benchmark']].append(t)
 rows={g[i]:allrows[g[i]] for i in range(5) for g in groups.values() if i<len(g)}
 assert len(rows)==18 and set(allrows)==set(rows)|set(done)
 print('VERIFIED',len(done),len(rows),flush=True)
 e.runtime()
 e.five.rows.update(rows)
 modules={'sweverified':e.swe,**{b:importlib.import_module(m+'.adapter') for b,m in [('tb21','tbnew'),('swepro','pronew'),('longcli','longnew')]}}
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
 save(D/'plan.json',dict(tasks=list(rows),method='base',workers=8,prior="base-sol7-20261225",config=e.cfg,proof=proof,pid=os.getpid(),pins={f:sha(D/f)for f in ['runner.py','common.py','loader.mjs','check.mjs']}))
 with concurrent.futures.ThreadPoolExecutor(8)as pool:list(pool.map(run,rows.values()))
 print('END',time.time())

