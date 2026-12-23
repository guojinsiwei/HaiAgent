"""Transition guard for only the already-loaded, uncapped DSH dispatcher."""
import datetime, fcntl, json, os, subprocess, time, traceback
from pathlib import Path
D=Path(__file__).resolve().parent
B=D.parent
PID=448198
PLAN='d8cf0c16df5dcf7723a665d341ad3adaf4ec1ea739ad1f31723bb09ea9eeae08'
ROLES={'agent','completion','main','solver','chat','default'}
def read(p):
    return json.loads(p.read_bytes())
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
def save(p,item):
    tmp=p.with_suffix('.tmp')
    tmp.write_text(json.dumps(item))
    tmp.replace(p)
def alive():
    p=Path('/proc')/str(PID)
    return p.exists() and (p/'cwd').resolve()==B and b'dispatch.py\0--run' in (p/'cmdline').read_bytes()
def bound(d):
    return any((d/n).exists() for n in ('meter.json','solved.json','interruption.json','official.json','turns200-stop.json'))
def retire(d,n):
    ready=read(d/'ready.json')
    assert ready['plan']==PLAN and d.parent.name==ready['arm'] and str(ready['repeat'])==d.parents[1].name and ready['point']==d.parents[2].name
    c=ready['sandbox']
    assert c.startswith('mot-cl-solve-')
    mounts={x['Destination']:Path(x['Source']) for x in json.loads(subprocess.check_output(['docker','inspect','--format','{{json .Mounts}}',c],timeout=5))}
    assert mounts['/audit']==d/'audit/device'
    ipc=mounts['/run/evo']
    assert ipc.parent==Path('/tmp') and ipc.name.startswith('dsh-fork-') and ipc.stat().st_uid==os.getuid() and not ipc.is_symlink()
    assert read(ipc/'config.json')['job']['id']==read(d/'job.json')['id']
    src=ipc/'gate.sock';dst=ipc/'turns200-closed.sock'
    assert src.is_socket() and not src.is_symlink() and not dst.exists()
    if bound(d) or not alive(): return
    assert n>=200
    # A connected request finishes normally. No more requests on this branch.
    rec=dict(plan=PLAN,at=now(),turns=n,target=200,reason='solver_turns',mode='live_guard',original_pid=PID,sandbox=c)
    with (d/'turns200-stop.json').open('x') as w:json.dump(rec,w)
    src.rename(dst)
    print('CAPPED',d.relative_to(B),rec,flush=True)
def watch():
    lock=(D/'guard.lock').open('a')
    fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    assert read(B/'design.json')['id']==PLAN
    cache={};last=0;active={};flush=0;errors=0
    while alive():
        try:
            if time.monotonic()-last>0.65:
                active={d:0 for d in (B/'runs').glob('*/*/*/attempt-*') if not bound(d)}
                last=time.monotonic()
            for d in list(active):
                path=d/'audit/host-ledger.jsonl'
                if not path.exists():continue
                pos,n=cache.get(d,(0,0))
                if path.stat().st_size!=pos:
                    with path.open('rb') as h:
                        h.seek(pos)
                        for line in h:
                            if not line.endswith(b'\n'):break
                            row=json.loads(line)
                            if row['event']=='request' and row['role'] in ROLES:n+=1
                            pos+=len(line)
                    cache[d]=pos,n
                active[d]=n
                if n>=200:
                    if not bound(d):retire(d,n)
                    del active[d]
            if time.monotonic()-flush>2:
                save(D/'watch.json',dict(pid=os.getpid(),at=now(),limit=200,errors=errors,active={str(d.relative_to(B)):n for d,n in active.items()}))
                flush=time.monotonic()
            time.sleep(.08)
        except Exception:
            errors+=1;traceback.print_exc();time.sleep(.25)
    print('CLOSED',now(),flush=True)
if __name__=='__main__':watch()
