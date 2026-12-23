"""Prepare a single clean retry only for the specific unfunded first R8 attempt."""
import os, fcntl, tempfile
from pathlib import Path
from engine import ROOT,read,save,check,lines,digest
import train
from stage import PATTERNS,SHARED
from build7 import replace

OLD='9bc5347ee26c3da2f937bd63c88e9023257d6f8e6c8e4c5dc93f8ace388d083b'
DEST=ROOT.with_name('delta-r8-retry1-20261216')

def inspect():
    check(ROOT==Path('/mnt/data3/surf3/delta-r8-20261216'),'root')
    check(digest(read('campaign.json'))==OLD and digest(train.inputs())==read('campaign.json')['inputs'],'manifest')
    check(digest(read('progress.json'))=='584f5c67deadd83645223487a243ecfc48fe7b586ec07afcaea08e92c48305e0'
        and digest(read('HOLD'))=='fa9833b7c33788b3e229ccb2c9a19a3755607a60a59e70c005e10d744ee1987a','hold changed')
    prior=[]
    for d in sorted((ROOT/'runs').iterdir()):
        x=read(d/'outcome.json')
        a=d/'child/audit'
        check(x['status']=='error' and not (a/'official.json').exists(),'existing result')
        if x['requests']:
            ev=lines(a/'provider-events.jsonl')
            last,=[e for e in ev if e['event']=='reconciliation_required']
            rejected,=[e for e in ev if e['event']=='response' and e['lease']==last['lease']]
            check(not last['output_delivered'] and rejected['status']==403 and
                'account balance is below' in rejected['error_message'] and x['reason']=='gpt_http_403'
                and x['requests']==x['settled']+1,'non-balance failure')
        else:
            check('paid entry held' in (d/'failure.log').read_text(),'unknown failure')
        prior.append(dict(key=d.name,outcome=digest(x),experiment=x['experiment'],
            settled=x['settled'],unresolved=x['requests']-x['settled'],tokens=x['physical']))
    check(len(prior)==10 and sum(x['unresolved'] for x in prior)==8 and
          sum(x['tokens'] for x in prior)==3305161,'accounting changed')
    return dict(original=str(ROOT),campaign=OLD,prior=prior,hold=digest(read('HOLD')),
        progress=digest(read('progress.json')),balance_at_stop=0.00055652)

def stage():
    os.umask(0o077)
    with open('controller.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        rec=inspect()
        check(not os.path.lexists(DEST),'already staged')
        with tempfile.TemporaryDirectory(dir=ROOT.parent,prefix='.r8-clean-') as path:
            folder=Path(path)
            for pattern in (*PATTERNS,'origin8.json','plan-g2.json'):
                for f in ROOT.glob(pattern):
                    check(f.resolve()==f and f.is_file(),'path')
                    out=folder/f.relative_to(ROOT)
                    out.parent.mkdir(exist_ok=True,parents=True)
                    out.write_bytes(f.read_bytes())
            for name in ('assets','projects','venv'):
                check((ROOT/name).resolve(strict=True)==SHARED/name,'dependency')
                (folder/name).symlink_to(SHARED/name,target_is_directory=True)
            (folder/'logs').mkdir()
            save(folder/'previous.json',rec)
            run=(folder/'run8.py').read_text()
            run=replace(run,"cfg=dict(name='R8-context-memory',","cfg=dict(name='R8-context-memory',retry_of=digest(read('previous.json')),")
            run=replace(run,"if max(failures.values(),default=0)>=3 and","if (failures['gpt_http_403'] or max(failures.values(),default=0)>=3) and")
            run=replace(run,"    freeze('campaign.json',cfg)","    from credit8 import admit\n    if mode=='start':admit()\n    freeze('campaign.json',cfg)")
            (folder/'run8.py').write_text(run)
            folder.rename(DEST)
        print(DEST,digest(rec))
if __name__=='__main__':stage()
