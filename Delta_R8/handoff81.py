"""Defer only the unopened validation queue. Never signal a solver."""
import os,time
from engine import ROOT,read,digest,check,save
from run81 import PARENT,PIN,intact
from budget81 import ID,original,DEST
PREV=ROOT.with_name('delta-r81-20261216')
REC=ROOT.with_name('delta-r81-recovery-20261216')
REPAIR={'7ea99ad4d23f9057a5a4':'4e8008617b977b0ba90aaec57adb77eb3585eec275b23170e965812c024a9036',
        '7f38277defd37ae17624':'c546deb28a0496f7eeab8cbd83f3dcf51ac58ec7ae86e479ca02f0555efdd219',
        '70557329584fe090cf37':'0942fa706bdb63fc2ce2693b7f186bb919c619dca6e7a730968922864869f418'}
MARK={'reason':'defer_not_started_validation_for_complete_24','campaign':PIN,
      'successor':'delta-r81-complete-20261216','keep_running_solver':True,'mypy':ID}
def no_other_dispatch():
    for directory in (PREV,REC):
        check(not any((directory/k).exists() for k in ('HOLD','USER-STOP','STOP','runs','campaign.json')),'active or held')
    check(not any((PARENT/k).exists() for k in ('STOP','USER-STOP','validation-cases.json','validation-lock.json')),'validation already started')
    for job,h in REPAIR.items():
        z=read(PARENT/'runs'/job/'outcome.json')
        check(digest(z)==h and z['status']=='error','failed branch changed')
def handoff():
    os.umask(0o077)
    check(ROOT.name==MARK['successor'],'wrong root')
    intact()
    original()
    check(read(DEST/'verified.json')['job']==ID,'grade')
    no_other_dispatch()
    p=read(PARENT/'progress.json')
    check(p['phase']=='train-3' and p['status']=='running' and not p['waiting'] and
         p['active']==['808b7922912c9c6947fe'] and p['counts']=={'scored':14,'error':1}
         and time.time()-p['time']<16,'not the last live worker')
    check(read(PREV/'watch.json')['phase']=='waiting_for_batch_3'
         and read(REC/'watch.json')['phase']=='recovery_queued','watchers changed')
    check(not (PARENT/'runs'/p['active'][0]/'outcome.json').exists(),'worker finished')
    save('transfer.json',dict(mark=MARK,original=p,previous=read(PREV/'watch.json'),recovery=read(REC/'watch.json')))
    # Atomic native stop for NEW assignments only. The running solver never reads
    # this flag after entry. Both former waiters check it before dispatch.
    save('drain.json',MARK)
    os.link(ROOT/'drain.json',PARENT/'HOLD')
    print('DEFERRED',read(PARENT/'progress.json')['active'])
if __name__=='__main__':handoff()
