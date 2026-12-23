"""One-shot controller handoff after all G1 jobs have entered their sandboxes."""
import os,sys,fcntl,time,traceback
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import run10 as runner
from feedback10 import summarize
from engine import read,save,check,ROOT,digest
from design10 import hashfiles

def verify():
    cfg=read('campaign.json')
    check(digest(cfg)=='4b58b19614e7025cf5dfe1b5a14fbcf09be5a5d157cc05c801d7da01d4e667a3' and
          cfg['source']==runner.signature(),'campaign drift')
    a=ROOT/'offline-evo10-3aduw4ki/workflow/audit'
    stats=summarize(a)
    check(stats['evo_followed']==1 and stats['after_evidence']==2,'unmatched tool receipts')
    return dict(reason='g1_metrics_handoff',campaign=digest(cfg),
        extension=hashfiles([ROOT/'ops'/p for p in ('feedback10.py','handoff10.py')]))

def main():
    os.umask(0o077)
    receipt=verify()
    if sys.argv[1]=='check':
        print(receipt);return
    check(sys.argv[1]=='start','mode')
    with open('handoff10.lock','a') as guard:
        fcntl.flock(guard,fcntl.LOCK_EX|fcntl.LOCK_NB)
        marker=ROOT/'HOLD'
        cases=read('g1-cases.json')
        check(len(cases)==20 and not Path('g1-feedback.json').exists(),'stage')
        save('feedback-armed.json',receipt)
        print('waiting for last G1 worker',flush=True)
        while True:
            check(not runner.blocked(),'operator hold')
            p=read('progress.json')
            check(p['phase']=='g1' and p['status']=='running','controller state')
            if not p['waiting'] and all((ROOT/'runs'/c['job']/name).is_file() for c in cases
                    for name in (['assignment.json'] if (ROOT/'runs'/c['job']/'outcome.json').exists()
                    else ['parent/audit/provider-events.jsonl'])):break
            time.sleep(3)
        check(receipt==verify(),'changed before handoff')
        # Creation is exclusive. Do not replace an operator or engineering hold.
        os.link('feedback-armed.json',marker)
        with open('controller10.lock','a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            p=read('progress.json')
            check(p['phase']=='g1' and p['status']=='held' and not p['active'] and not p['waiting'] and
                p['finished']==len(cases) and not Path('g1-feedback.json').exists(),'drain')
            check(marker.samefile('feedback-armed.json') and read(marker)==receipt==verify(),'hold changed')
            check(not any(Path(f).exists() for f in ('STOP','USER-STOP')),'operator stop')
            check(max(p['errors'].values(),default=0)<3 and not any(t in str(p['errors'])
                for t in ('401','403','quota','balance','route_mismatch')),'engineering hold')
            check(all((ROOT/'runs'/c['job']/'outcome.json').is_file() for c in cases),'partial')
            # Archive the old controller's expected boundary report. Keep all jobs.
            if Path('controller-error10.json').exists():
                check('batch interrupted' in read('controller-error10.json')['detail'],'unexpected error')
                os.rename('controller-error10.json','logs/g1-boundary.json')
            os.rename(marker,'feedback-applied.json')
            runner.summarize=summarize
            print('G1 drained, verified current policy and scores, continuing',flush=True)
            runner.launch('resume')

if __name__=='__main__':
    try:main()
    except Exception:
        save('handoff-error.json',dict(time=time.time(),detail=traceback.format_exc()))
        raise
