from bank import *
import subprocess as sp
import wire
NODE=os.environ.get('DELTA_NODE','node')
DROOT=ROOT/'delta01'
def freeze(tag,files,spec):
    src=read(ROOT/'delta-lock.json')['sources']
    assert len(src)==44 and all(sha((ROOT/'frozen'/k).read_bytes())==v for k,v in src.items())
    plan=mkplan()
    data=dict(delta='DELTA-20261208-5e342ae55aae',base_plan=plan['id'],tag=tag,spec=spec,
              config=plan['config'],node=sp.check_output([NODE,'--version'],text=True).strip(),
              files={k:sha((ROOT/k).read_bytes())for k in files+['delta_common.py','delta-lock.json','bank.py']})
    data['id']=sha(serial(data))
    path=DROOT/tag/'design.json'
    if not path.exists():save(path,data)
    assert read(path)==data
    wire.EXP=EXP+'/delta01/'+tag
    return data
def checkroute():
    conn,p=route.connect()
    conn.close()
    print(now(),'pinned',p['origins'],flush=True)
def node_call(script,params):
    r=sp.run([NODE,script],input=serial(params),stdout=sp.PIPE,stderr=sp.PIPE,timeout=45,cwd=ROOT)
    if r.returncode!=0:raise Fault('node: '+redact(r.stderr.decode(errors='replace')[:240]))
    return json.loads(r.stdout)
class Verified(Metered):
    def ask(self,*a,**kw):
        for i in range(2):
            try:return super().ask(*a,**kw)
            except Fault as err:
                if i or 'Fault: thinking on'!=str(err):raise
                time.sleep(1)
def pooled(fn,jobs,workers,d):
    errors=[]
    with cf.ThreadPoolExecutor(workers) as pool:
        fs={pool.submit(fn,j):j for j in jobs}
        for ix,f in enumerate(cf.as_completed(fs),1):
            if f.exception():
                errors.append(dict(job=fs[f],error=redact(f.exception())))
                print(now(),'error',str(fs[f])[:120],redact(f.exception()),flush=True)
            if ix%8==0 or ix==len(fs):
                save(d/'progress.json',dict(at=now(),processed=ix,total=len(fs),errors=errors))
                print(now(),ix,len(fs),'errors',len(errors),flush=True)
    print(now(),'drained',flush=True)

