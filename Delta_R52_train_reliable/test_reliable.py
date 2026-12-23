"""Full scheduling replay with real tickets, no external calls or official grades."""
from pathlib import Path
import tempfile,os,threading,time
from unittest.mock import patch
import reliable as r, bridge
from engine import *
from collections import Counter
def main():
    hist,tickets=bridge.audit()
    records=bridge.plan(tickets)
    print('real recovery scope',list(records),flush=True)
    check(bridge.PREFIX|bridge.HYDRA|{bridge.PANDAS}<=records.keys(),'missing engineering repairs')
    check(not any('mypy-11134' in task or 'mypy-14569' in task or 'hydra-1265' in task for task in records),'nonrepairable item')
    source=ROOT
    actual=r.t.available(r.t.pool())
    with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
        root=Path(tmp);os.chdir(root)
        calls=[]
        def mock(row,exp,parent,child,root):
            calls.append(row['id'])
            root.mkdir(exist_ok=True,parents=True)
            check(not (root/'outcome.json').exists(),'duplicate')
            if row['id'] in records:
                check(exp==digest(records[row['id']]) and records[row['id']]['arms']==dict(parent=parent,child=child),'policy')
                check(make(row,'parent',exp,parent)['prefix_requests']==0,'prefix')
            status='ineligible'
            out=dict(task=row['id'],group=row['group'],domain=row['benchmark'],split=row['split'],experiment=exp,status=status)
            time.sleep(.02)
            save(root/'outcome.json',out)
            return out
        # Simulate a final handover without touching the live training paths.
        prior=[dict(x,status='ineligible') if x['status']=='previous' and x['task'] not in records else x for x in hist]
        selected={k:tickets[k] for k in records}
        save(root/'handoff.json',read(source/'handoff.json'))
        save(root/'gym_prepare.json',dict(status='ready'))
        try:
            with patch.multiple(r,ROOT=root,setup=lambda:None,audit=lambda:(prior,selected),attempt=mock,
                     config=lambda:dict(simulation=True)),patch.multiple(bridge,ROOT=root,attempt=mock),\
                 patch.multiple(r.t,pool=lambda:actual,available=lambda x:x),patch.object(r.gate,'verify',return_value={}):
                r.run()
                check(read('progress.json')['status']=='complete','did not continue')
                check(set(records)<=set(calls) and len(calls)==len(set(calls)),'duplicate tickets')
                check(all(k in records or k not in {x['task'] for x in hist} for k in calls),'previous score repeated')
                check(sum(x['committed'] for x in read('progress.json')['train'].values())==158,'train quota')
                r.run()
                check(len(calls)==len(set(calls)),'repeated after restart')
                print('RECOVERY_SIM_OK',len(records),len(calls))
        finally:os.chdir(source)
if __name__=='__main__':main()
