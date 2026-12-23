"""Grade actual mini submissions. A verifier incident never consumes another solver run."""
from bank import *
import subprocess as sp
from collections import Counter
ARMS=['fixed','ead','rb']
def verify(a,t):
    from env_swe import grade
    item=ITEMS[t]
    assert a in ARMS and t in mkplan()['tasks']
    d=solved(a,t)
    record=read(d/'solved.json')
    assert not (d/'official.json').exists()
    patch=(d/'submission.diff').read_bytes() if record['status']=='Submitted' else b''
    assert record['patch_sha']==sha(patch)
    out=d/'grades'/uuid.uuid4().hex
    r=grade(item,patch.decode(),out)
    assert r['task']==t and r['commit']==item['commit'] and r['patch_sha256']==sha(patch)
    r.update(at=now(),run=record['plan'],arm=a,submitted=record['status']=='Submitted',
             evaluator={f.name:sha(f.read_bytes()) for f in (ROOT/'evaluator').glob('*') if f.suffix in ('.py','.sh')})
    save(out/'receipt.json',r)
    if r['status']=='graded' and type(r['score']) is int and r['score'] in (0,1):
        save(d/'official.json',r)
    print(now(),a,t,r['status'],r['score'],r.get('reason',''),flush=True)
def assess(j):
    sp.run([sys.executable,'-Bu',__file__,*j],check=True)
def main():
    lock=singleton('scoring')
    p=mkplan()
    jobs=[(a,t) for t in p['tasks'] for a in ARMS]
    active={};seen=set()
    with cf.ThreadPoolExecutor(2) as pool:
        while True:
            for j,f in list(active.items()):
                if f.done():
                    del active[j]
                    if f.exception():print(now(),'assess error',j,type(f.exception()).__name__,flush=True)
            scores={a:Counter() for a in ARMS};pending=[];issues=[]
            for j in jobs:
                a,t=j;d=solved(a,t)
                if not d:continue
                scores[a]['done']+=1
                if (d/'official.json').exists():
                    scores[a]['graded']+=1;scores[a]['pass']+=read(d/'official.json')['score'];continue
                if j in active:continue
                if j in seen:issues.append(j);continue
                if ITEMS[t]['repo'] in ('pydata/xarray','pylint-dev/pylint') and not (ROOT/'offline-verified.json').is_file():continue
                pending.append(j)
            if not (ROOT/'HOLD').exists():
                for j in pending[:max(0,2-len(active))]:
                    seen.add(j)
                    active[j]=pool.submit(assess,j)
            save(ROOT/'grades.json',dict(updated=now(),pid=os.getpid(),scores=scores,active=list(active),issues=issues))
            if not active and sum(s['done'] for s in scores.values())==90 and sum(s['graded'] for s in scores.values())+len(issues)==90:break
            if not active and (ROOT/'HOLD').exists():break
            if not active and not pending and (ROOT/'dispatch.json').exists():
                info=read(ROOT/'dispatch.json')
                if not info['active'] and (ROOT/'offline-verified.json').exists():break
            time.sleep(6)
if __name__=='__main__':
    if len(sys.argv)==3:verify(*sys.argv[1:])
    else:main()

