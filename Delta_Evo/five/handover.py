"""One handoff to the same scheduler after today's first eight jobs drain."""
import fcntl,importlib,sys,time,os,traceback
from pathlib import Path
import schedule, five, qualify
from five import ROOT,read,save,check,digest,sha
from contextlib import contextmanager
from hashlib import sha256

HOLD=(156322260,1797512651908372303)
BASE='7e6ccf047a96498d61f20d081296f498c5732df2e42e4cd8e9ff944aaefb1575'
def paused():
    s=Path('HOLD').stat()
    return (s.st_ino,s.st_mtime_ns)==HOLD and s.st_size==0 and not Path('STOP').exists() and not Path('USER-STOP').exists()
def modules(bench):
    names={'sweverified':'swe.adapter_swe','tb21':'term.adapter_term','longcli':'term.adapter_long','swepro':'swe.adapter_pro'}
    return importlib.import_module(names[bench])
def rollover():
    five.gate.MODEL=five.MODEL
    # Use only the pause registered before transferring unstarted tasks.
    check(paused() and read('campaign.json')['source']==five.ex.signature()==BASE,'operator or code change')
    check(not Path('plans/longcli.ready').exists(),'longcli not gated')
    pending=read('plans/longcli.json')
    check(not any((ROOT/'runs'/c['job']).exists() for c in pending['jobs']),'a longcli trial started')
    archive=ROOT/'logs'/'longcli-before-qualification'
    archive.mkdir()
    for ext in ('accepted','unready','json'):
        p=Path('plans/longcli.'+ext)
        if p.is_file():p.rename(archive/p.name)
    save(archive/'issue.json',dict(reason='negative controls showed a missing gmock dependency and a broken upstream manifest',trials=0))
    save('logs/handover-lock.json',dict(code=sha(__file__),source=BASE,pause=HOLD,at=time.time()))
    print('STAGED, waiting for original workers',flush=True)
    with open('five.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        previous=read('progress.json')
        check(not previous['active'] and paused(),'earlier worker or new operator status')
        for d in (ROOT/'runs').iterdir():
            check((d/'outcome.json').is_file() and read(d/'assignment.json')['row']['benchmark'] in ('appworld','sweverified'),'open job')
        check(not any(any(x in str(z.get('reason')) for x in ('401','403','quota','balance','route_mismatch')) for z in previous['errors']),'provider hold')
        check(sha(__file__)==read('logs/handover-lock.json')['code'] and five.ex.signature()==BASE,'code changed')
        save('logs/drained.json',previous)
        Path('HOLD').rename(archive/'pause')
        print('HANDOVER',previous['finished'],flush=True)
        schedule.run()
def release(b):
    check(b in ('longcli','swepro'),'scope')
    check(not any(Path('plans/'+b+'.'+s).exists() for s in ('accepted','ready','json')),'already verified')
    check(not any(read(d)['row']['benchmark']==b for d in Path('runs').glob('*/assignment.json')),'prior execution')
    # Only the zero-call offline probes may run in parallel with the initial drain.
    if Path('HOLD').exists():
        check(paused(),'other hold')
        five.route=lambda:five.relay10._route(five.gate)
        five.ex.blocked=lambda: (Path('HOLD').exists() and not paused()) or any(Path(p).exists() for p in ('STOP','USER-STOP'))
    five.init()
    qualify.qualify(b)
    check(not five.ex.blocked(),'operator pause')
    save(Path('plans/'+b+'.ready'),dict(at=time.time(),adapter=sha(modules(b).__file__),pin=read('plans/'+b+'.json')['pin']))
if __name__=='__main__':
    os.umask(0o077)
    five.module=modules
    mode,=sys.argv[1:]
    with open('logs/handoff-'+mode+'.lock','a') as f:
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if mode=='transfer':rollover()
        else:release(mode)
