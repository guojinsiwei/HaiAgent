"""Exercise two-wave scheduling without opening a model socket or touching the live ledger."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import run_r6 as s
from engine import read,check,save
def run(regress):
    root=s.ROOT
    def fake(row,item,learned,gen):
        data,policy,audit,p,origin=s.prepare(row,item,learned,gen)
        action=policy[row['state']]
        old=s.by_action(row)
        check(action not in old,'already bought')
        control=old.get('native') or old[item['target']]
        v=dict(score=control['score'],tokens=control['tokens'],policy={row['state']:action})
        if regress and item['mode']=='transfer':v.update(score=0)
        return dict(status='matched',task=row['task'],mode=item['mode'],origin=row['experiment'],
                    split='train',state=row['state'],group=row['group'],context=row['context'],
                    new=v,requested=0,target=item['target'],regression=bool(regress and item['mode']=='transfer'))
    with tempfile.TemporaryDirectory(prefix='test-r6-') as temp:
        t=Path(temp)
        for name in ('history-r6.json','replayed.json'):
            save(t/name,read(root/name))
        def isolate(name,obj):
            path=t/name
            check(path.resolve().is_relative_to(t.resolve()),'outside temp')
            return save(path,obj)
        with patch.object(s,'ROOT',t),patch.object(s,'save',isolate),patch.object(s,'reservation',lambda:0),patch.object(s.gate,'verify',lambda:{}),patch.object(s,'run_one',fake):
            with patch.object(s.engine,'setup',lambda:None):
                s.main(True)
            end=read(t/'progress.json')
            check(end['status']=='complete' and end['wave']==2,'not completed')
            check(len(end['matched'])+len(end['skipped'])==6 and (not regress or len(end['skipped'])==2),'transfer stop')
            print('OFFLINE_SCHEDULER',len(end['matched']),len(end['skipped']),end['status'])
if __name__=='__main__':
    s.engine.setup()
    run(False)
    run(True)
