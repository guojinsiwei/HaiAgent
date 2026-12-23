"""Synthetic outcome checks, isolated from all actual model requests and benchmark scores."""
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
from unittest.mock import patch
import os
import train as t
from engine import save,read,check,digest

def test():
    old=Path.cwd()
    with TemporaryDirectory(dir=old,prefix='offline-schedule-') as path:
        root=Path(path)
        rows=[dict(id=f'{d}/{s}/{i}',group=f'{d}/{s}/{i}',benchmark=d,split=s)
              for d in t.DOMAINS for s in ['train','validation'] for i in range(15)]
        counts=Counter()
        def simulate(row,exp,parent,child,root):
            file=root/'outcome.json'
            if file.exists():return read(file)
            root.mkdir()
            counts['paid-equivalent']+=1
            d=row['benchmark']
            if parent['solo']=='deepen':counts['used']+=1
            if row['split']=='validation':
                check(child['solo']=='deepen' and parent==t.NATIVE,'not frozen')
                counts['validation']+=1
            def result(p):return dict(score=int(p['solo']=='deepen'),policy=p,physical=100,tokens=100)
            out=dict(experiment=exp,domain=d,group=row['group'],task=row['id'],split=row['split'],
                     status='matched',parent=result(parent),child=result(child),state='solo')
            save(file,out)
            return out
        os.chdir(root)
        try:
            with patch.multiple(t,ROOT=root,pool=lambda:rows,available=lambda x:x,setup=lambda:None,
                        TARGET={d:11 for d in t.DOMAINS},inputs=lambda:dict(offline=True),attempt=simulate),\
                 patch.object(t.gate,'verify',return_value={'offline':True}):
                t.run()
                before=counts.copy()
                check(read('progress.json')['status']=='complete' and counts['used']>0,'no learned execution')
                frozen=read('frozen.json')
                check(counts['validation']==30 and counts['paid-equivalent']==52,'allocation')
                t.run()
                check(counts==before and frozen==read('frozen.json'),'replay duplicated a trial')
                print('OFFLINE_SCHEDULE_OK',dict(counts),frozen['policy'])
        finally:os.chdir(old)

if __name__=='__main__':test()
