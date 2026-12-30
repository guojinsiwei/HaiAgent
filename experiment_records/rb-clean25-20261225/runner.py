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
 global rows,mem
 check()
 idx=read(D/'index.json');assert idx['goals']==manifest()
 rows=tasks();mem={}
 for k,r in rows.items():
  s=idx['pairs'][k]['source'];v=read(D/'induction'/s/'memory.json')
  assert v['task']==s and s!=k and v['hash']==e.digest(v['text']) and v['trace']==sha(sources()[s][1])
  mem[k]=dict(task=k,origin=s,text=v['text'],hash=v['hash'])
 e.runtime()
 e.five.rows.update(rows)
 modules={'sweverified':e.swe,**{b:importlib.import_module(m+'.adapter') for b,m in [('tb21','tbnew'),('swepro','pronew'),('longcli','longnew')]}}
 e.five.module=modules.__getitem__
 def make(row,arm,exp,policy,prefix=None):
  assert not prefix and arm=='parent'
  return dict(native(row,arm,exp,policy),source=sha(D/'loader.mjs'),memoryHash=mem[row['id']]['hash'])
 e.engine.make=make;e.engine.invoke=invoke
def sh(*args):
 return subprocess.check_output(['docker',*args],timeout=80).decode().strip()
@contextlib.contextmanager
def box(spec,job,audit,broker):
 name='rb-'+uuid.uuid4().hex[:15]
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
  sh('exec',name,'bash','-c','set -e; command -v timeout; for p in /audit /run/evo /opt/delta2_evo /rb /tests /solution /appworld/data/tasks /var/run/docker.sock; do if test -e "$p"; then echo "$p" >&2; exit 1;fi;done')
  save(audit/'isolation.json',dict(image=spec['image'],network=args[i],masked=masks,verified=True))
  args[i]='none'
  with socketserver.UnixStreamServer(str(broker/'broker.sock'),Handler) as srv:
   th=threading.Thread(target=srv.serve_forever,daemon=True);th.start()
   try:yield dict(spec,dockerArgs=[*args,*masks,*e.host.bind(broker,'/rb'),*e.host.bind(H/'python','/opt/kz-python')])
   finally:srv.shutdown();th.join()
 finally:sh('stop','-t','1',name)
def invoke(job,spec,audit,parent=None,test_gate=None,offline=False):
 check();assert parent is None and test_gate is None
 with tempfile.TemporaryDirectory(dir=D) as dn,tempfile.TemporaryDirectory(dir='/tmp') as bn:
  tmp=P(dn);broker=P(bn);save(broker/'selected.json',mem[job['task']])
  mounts=e.engine.prepare_files(dict(job,source=e.N),tmp)
  shutil.copyfile(D/'loader.mjs',tmp/'host/pair-loader.mjs')
  tr=tmp/'host/transport.mjs';s=tr.read_text();needle='const guardedFetch=(url,init)=>{'
  assert s.count(needle)==1
  tr.write_text("import * as rbfs from 'node:fs';\n"+s.replace(needle,needle+"""
    if(!rbfs.existsSync('/audit/injection.json')){
     const m=JSON.parse(rbfs.readFileSync('/rb/selected.json'));
     if(!init.body.includes(JSON.stringify(m.text).slice(1,-1)))throw Error('Missing RB memory');
     rbfs.writeFileSync('/audit/injection.json',JSON.stringify({hash:m.hash}),{flag:'wx'});
    }
  """))
  def bind(src,dst,read_only=True):return e.host.bind(mounts.get(src,src),dst,read_only)
  orig=e.launch.solve
  run=types.FunctionType(orig.__code__,dict(orig.__globals__,bind=bind,reviewer=lambda *a:contextlib.nullcontext()),orig.__name__,orig.__defaults__)
  run.__kwdefaults__=orig.__kwdefaults__
  with box(spec,job,audit,broker) as ctl:run(job=job,spec=ctl,directory=audit,evo_policy=tmp/'policy.json',offline=offline)
 assert read(audit/'injection.json')['hash']==job['memoryHash']
 if not offline:subprocess.run([str(L/'assets/node/bin/node'),str(D/'check.mjs'),str(audit)],check=True,timeout=90)
 return True
def smoke(r):
 job=e.engine.make(r,'parent',e.digest(['rb',r['id']]),policy)
 d=D/'offline'/uuid.uuid4().hex;d.mkdir(parents=True);print('test',r['id'],d)
 with tempfile.TemporaryDirectory(dir=D) as dn:
  w=P(dn);(w/'EVO_TASK.md').write_text('Offline smoke test. Reply OK.')
  e.host.invoke(lambda spec:invoke(job,spec,d,offline=True),job,r['image_id'],['--network','none',*e.host.bind(w,r['workdir'],False)],r['workdir'])
 assert not any(x['event'] in ('headers','settled') for x in e.engine.lines(d/'host-ledger.jsonl'))
 print('pass',r['id'])
if __name__=='__main__':
 init()
 if sys.argv[1]=='smoke':smoke(rows['tb21:gcode-to-text'])
