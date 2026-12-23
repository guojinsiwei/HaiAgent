"""Exercise the real continuation driver without network, Docker or paid calls."""
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
import train as t
import continuation as c
from engine import read,save,digest,check,NATIVE

def test():
    old=Path.cwd()
    source=c.batches()[:3]
    with tempfile.TemporaryDirectory(dir=old,prefix='offline-transition-') as path:
        root=Path(path);fake=root/'r1';fake.mkdir()
        (fake/'HOLD').touch()
        save(root/'handover.json',dict(experiment=c.OLD_ID,batch=2))
        ordered=t.pool()
        for b in source:
            p=fake/'runs'/f"{b['index']:04d}"
            p.mkdir(parents=True)
            original={}
            for r in b['rows']:
                task=r['id']
                folder=p/digest(task)[:16];folder.mkdir()
                item=dict(experiment=digest(b),domain=r['benchmark'],task=task,split='train',group=r['group'],
                          status='error' if task in c.KNOWN else 'ineligible')
                save(folder/'outcome.json',item)
                original[task]=item
            save(p/'done.json',dict(results=digest(original),policy={d:NATIVE for d in t.DOMAINS}))
        calls=[]
        def mock(row,exp,root,parent,child):
            calls.append((row['id'],parent,child))
            return dict(task=row['id'],domain=row['benchmark'],split='train',experiment=exp,group=row['group'],
                 status='matched',state='solo',parent=dict(policy=parent,tokens=90,score=1),
                 child=dict(policy=child,tokens=100,score=1))
        def run():
            h={d:[] for d in t.DOMAINS}
            policy={}
            c.resume('mock',ordered,t.locked,h,policy)
            results=[x for domain in h.values() for x in domain]
            check(len(results)==len(set(x['task'] for x in results))==10,'non-unique history')
            check({x['task'] for x in results if x['status']=='matched'}==set(c.KNOWN),'not replaced')
            check(len(calls)==4 and {r[0] for r in calls}==set(c.KNOWN),'unexpected dispatch')
        os.chdir(root)
        try:
            with patch.multiple(c,OLD=fake,ROOT=root,batches=lambda:source,attempt=mock,
                       failures=lambda d:c.KNOWN.get(read(d/'outcome.json')['task'])):
                run(); run()
                for task,parent,child in calls:
                    b=next(b for b in source if any(r['id']==task for r in b['rows']))
                    check(b['arms'][task.split(':')[0]]==dict(parent=parent,child=child),'policy mismatch')
        finally:os.chdir(old)
        print('HANDOVER_REPLAY_OK four repaired pairs, six retained, no duplicate jobs on restart')
if __name__=='__main__':test()
