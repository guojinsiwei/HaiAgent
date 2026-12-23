from pathlib import Path
import os,time,tempfile,threading
from unittest.mock import patch
import parallel as p
from engine import read,save,check,NATIVE
from admission import Admission
from concurrent.futures import ThreadPoolExecutor
from delta2_evo.deployment import launch
def verify():
    orig=Path.cwd()
    with tempfile.TemporaryDirectory(dir=orig) as temp:
        root=Path(temp)
        a=Admission(4,lambda:2)
        counter=0
        peak=0
        lock=threading.Lock()
        def worker(i):
            nonlocal counter,peak
            folder=root/str(i)
            folder.mkdir()
            with a.slot(folder,'test'):
                with lock:
                    counter+=1;peak=max(peak,counter)
                time.sleep(.03)
                with lock:counter-=1
            return launch.excluded(folder)
        with patch.object(p.gate,'SLOTS',a), ThreadPoolExecutor(8) as pool:
            waits=list(pool.map(worker,range(8)))
        check(peak==2 and max(waits)>.04,'admission')
        print('ADMISSION_OK',peak,max(waits))
        h,j=p.audit()
        for d in p.t.DOMAINS:
            seed=p.bootstrap(d,h,j)
            if seed:print('SOURCE_OK',d,len(seed['history']),seed['policy'])
        roles=p.t.DOMAINS
        rows=[dict(id=d+str(i)+s,benchmark=d,group=d+str(i)+s,split=s) for d in roles
                for s in ('train','validation') for i in range(15)]
        calls=[]
        block=threading.Event()
        old=root/'old';old.mkdir()
        (old/'HOLD').write_text('R3p transfer')
        def fake(row,exp,root,parent,child):
            calls.append(row['id'])
            if row['id']=='appworld0train':
                check(block.wait(5),'idle waiting for slow pair')
            if len(calls)>=11:block.set()
            if row['split']=='validation':
                check(child['solo']=='deepen' and parent==NATIVE,'validation protocol')
            def res(x):return dict(policy=x,score=int(x['solo']=='deepen'),tokens=100)
            x=dict(task=row['id'],group=row['group'],domain=row['benchmark'],state='solo',experiment=exp,split=row['split'],
                   parent=res(parent),child=res(child),status='matched')
            root.mkdir()
            save(root/'outcome.json',x)
            return x
        def seed(d,*args):
            return dict(policy=NATIVE,history=[],domain=d)
        os.chdir(root)
        try:
            with patch.multiple(p,ROOT=root,R3=old,setup=lambda:None,bootstrap=seed,attempt=fake,
                 config=lambda:dict(simulated=True),audit=lambda:([],{})),patch.multiple(p.t,
                 TARGET={d:13 for d in roles},pool=lambda:rows,available=lambda r:r),patch.object(p.gate,'verify',return_value={}):
                p.run()
                check(read('progress.json')['status']=='complete','did not complete')
                before=len(calls)
                p.run()
                check(before==len(calls)==len(set(calls))==56,'duplicate jobs')
                print('PARALLEL_OK',len(calls),read('progress.json')['validation'])
        finally:os.chdir(orig)
if __name__=='__main__':verify()
