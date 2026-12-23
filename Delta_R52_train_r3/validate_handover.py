"""Dry-run the handover with frozen historical receipts and simulated new outcomes."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import train as t, continuation as c
from engine import save,read,digest,check
def test():
    real=c.batches()
    ordered=t.pool()
    jobs=c.assessed(real,ordered)
    with tempfile.TemporaryDirectory(dir=t.ROOT) as tmp:
        root=Path(tmp)
        old=root/'old'
        old.mkdir()
        (old/'HOLD').touch()
        save(root/'handover.json',dict(experiment=c.OLD_ID,batch=real[-1]['index']))
        seed=c.previous()
        calls=[]
        for b in real:
            p=old/'runs'/f"{b['index']:04d}"
            p.mkdir(parents=True)
            originals={}
            for r in b['rows']:
                task=r['id']
                _,_,d=jobs[task]
                result=d/'outcome.json'
                if result.exists():
                    originals[task]=c.restored(b,r,d)
                    if c.failures(d)=='held_before_start':jobs.pop(task)
                else:
                    jobs.pop(task)
                if task not in jobs:
                    f=p/digest(task)[:16]
                    f.mkdir()
                    jobs[task]=(b,r,f)
                    originals[task]=dict(task=task,domain=r['benchmark'],split='train',group=r['group'],experiment=digest(b),status='ineligible')
                    save(f/'outcome.json',originals[task])
            save(p/'done.json',dict(results=digest(originals),policy={d:t.NATIVE for d in t.DOMAINS}))
        def mock(row,exp,root,parent,child):
            task=row['id']
            check(task in c.KNOWN and jobs[task][0]['arms'][row['benchmark']]==dict(parent=parent,child=child),'wrong repair')
            calls.append(task)
            return dict(task=task,domain=row['benchmark'],split='train',experiment=exp,group=row['group'],
                 status='matched',state='solo',parent=dict(policy=parent,tokens=90,score=1),
                 child=dict(policy=child,tokens=100,score=1))
        with patch.multiple(c,ROOT=root,OLD=old,batches=lambda:real,assessed=lambda *a:jobs,previous=lambda:seed,
                     restored=lambda b,r,d:read(d/'outcome.json'),attempt=mock,
                     save=lambda p,x:save(root/p,x)):
            for _ in range(2):
                h={d:[] for d in t.DOMAINS}
                c.resume('mock',ordered,t.locked,h,{})
                tasks=[x['task'] for domain in h.values() for x in domain]
                check(len(tasks)==len(set(tasks))==len(seed)+sum(len(b['rows']) for b in real),'duplicate')
                check(len(calls)==len(c.KNOWN) and set(calls)==set(c.KNOWN),'wrong number of attempts')
        print('HANDOVER_OK',len(tasks),len(calls))
if __name__=='__main__':test()
