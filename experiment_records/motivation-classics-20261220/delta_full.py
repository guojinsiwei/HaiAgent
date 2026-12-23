"""Natural, full-issue execution. Historical solves are never dispatched."""
from delta_transport import *
from delta_solve import run
from env_swe import grade, checked
from evaluator.official import material
D=DROOT/'full'
grading=threading.Semaphore(1)
class FullClient(PairedClient):
    def ask(self,*args,**kw):
        for attempt in range(2):
            try:return super().ask(*args,**kw)
            except Fault as err:
                # No tool has executed on a refused model reply. Preserve the original
                # time, all request journals and budget during this retry.
                if attempt or str(err) not in (*EMPTY,'Fault: thinking on','Fault: unaccounted output tokens'):raise
                time.sleep(7)
def mark(t,d,record):
    with grading:
        if (d/'official.json').exists():return
        patch=(d/'submission.diff').read_bytes() if record['status']=='Submitted' else b''
        assert record['patch_sha']==sha(patch)
        for n in range(2):
            out=d/'grades'/uuid.uuid4().hex
            r=grade(ITEMS[t],patch.decode(),out)
            assert r['task']==t and r['commit']==ITEMS[t]['commit'] and r['patch_sha256']==sha(patch)
            r.update(at=now(),run=record['plan'],arm='delta',submitted=record['status']=='Submitted',evaluator=ev)
            save(out/'receipt.json',r)
            print(now(),'grade',t,r['status'],r.get('score'),r.get('reason',''),flush=True)
            if r['status']=='graded' and type(r['score']) is int and r['score'] in (0,1):
                save(d/'official.json',r)
                return
            if 'patch' in str(r.get('reason','')).lower():break
        raise Fault('ungraded; preserve submitted patch')
def trial(t):
    parent=D/t
    if list(parent.glob('attempt-*/official.json')):return
    for d in sorted(parent.glob('attempt-*')):
        if (d/'solved.json').exists():
            return mark(t,d,read(d/'solved.json'))
    for i in (1,2):
        d=parent/('attempt-%02d'%i)
        if (d/'failed.json').exists():continue
        if (d/'started.json').exists():raise Fault('unresolved attempt')
        if (ROOT/'HOLD').exists():raise Fault('held')
        if len(health)>=10 and not any(list(health)[-10:]):raise Fault('paused: mode drift')
        # A fresh container and fresh limits only on definitive engineering failure.
        try:r=run(ITEMS[t],'delta','',d,plan,client_cls=FullClient)
        except Exception as e:
            if i==2 or not (d/'failed.json').exists() or not re.search('thinking on|unaccounted output|empty model content|HTTP 50[234]|timed out|RemoteDisconnected|Connection reset',redact(e)):raise
            time.sleep(10)
            continue
        return mark(t,d,r)
    raise Fault('engineering retries exhausted')
if __name__=='__main__':
    guard=singleton('delta-full')
    p=mkplan()
    assert (ROOT/'offline-verified.json').is_file()
    for t in p['tasks']:
        assert material(checked(ITEMS[t])) and all(solved(a,t) for a in ('fixed','ead','rb'))
    ev={f.name:sha(f.read_bytes())for f in (ROOT/'evaluator').glob('*') if f.suffix in ('.py','.sh')}
    design=lockplan('full',['delta_full.py','delta_driver.mjs','delta_solve.py','mini/bridge.py','env_swe.py','offline-verified.json'],
      dict(tasks=p['tasks'],policy=p['policy'],evaluator=ev,arm='delta',T=.3,workers=2,
           purpose='Delta-on-mini, natural triggers, no prior, fresh official verifier. Historical solves use a different API alias: descriptive comparison only.'))
    plan=dict(p,id=design['id'],config=design['spec']['effective_config'])
    print(now(),'frozen',len(plan['tasks']),design['id'],flush=True)
    if '--test' not in sys.argv:
        assert 0<int(sys.argv[1])<=2
        checkroute()
        pooled(trial,plan['tasks'],int(sys.argv[1]),D)

