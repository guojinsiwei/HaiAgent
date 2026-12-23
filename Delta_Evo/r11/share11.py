"""Handoff from our idle, post-synthesis waiter to a bounded validation-only runner."""
import os,sys,time,fcntl,signal,threading,contextlib,traceback
from pathlib import Path
import evolve11 as e
from engine import ROOT,check,read,save,digest,gate
from design10 import locked,hashfiles
from scan11 import PREV
import experiment10 as ex

def remaining():
    s=read(PREV/'progress.json')
    check(s['phase']=='validation' and not s['waiting'] and len(s['active'])<=3,
          'previous wave no longer draining')
    return set(s['active'])

class Sharing:
    def __init__(self,active):
        self.initial=active
        self.mutex=threading.Condition()
        self.live=set()
        self.waiting=set()

    def reserve(self):
        active=remaining()
        check(active<=self.initial,'unrelated previous wave')
        return len(active)

    def log(self):
        save('worker-slots11.json',dict(live=sorted(self.live),waiting=sorted(self.waiting),
             previous=self.reserve(),time=time.time()))

    def run(self,case):
        k=case['job']
        with self.mutex:
            self.waiting.add(k)
            self.log()
            while len(self.live)+self.reserve()>=8:
                self.mutex.wait(1)
            self.waiting.remove(k)
            check(not ex.blocked(),'operator hold')
            self.live.add(k)
            self.log()
        try:
            return original(case)
        finally:
            with self.mutex:
                self.live.remove(k)
                self.log()
                self.mutex.notify_all()

original=ex.run_one
def inspect():
    check(ROOT==Path.cwd() and ROOT.name=='delta-evo-r11-20261217' and not ex.blocked() and
          not any(os.path.lexists(k) for k in ('runs','campaign.json','progress.json','validation-cases.json')),
          'already started or stopped')
    design=read('design11.json')
    frozen=read('evolved11.json')
    program,=frozen['candidates']
    check(frozen['study']==digest(design) and design['source']==e.code() and
          frozen['behavior']==e.g.fingerprint(program),'study drift')
    cfg=e.inherited()
    check(digest(cfg)==design['cfg'] and cfg['workers']==8 and cfg['api_slots']==4,'scope')
    cfg.update(evolution=digest(frozen),harness=e.code())
    check(digest(cfg)==read('accepted11.json')['hash'] and
          digest(cfg)=='47a91d609d850b0f12e01d6f4989daed4963c878f0a512d3650d0989bb17f716',
          'change after acceptance')
    check(len(list(Path('generation').glob('proposal-*')))==1 and
          read('generation/proposal-001/result.json')['audit']['ok'],'pending proposal')
    e.audit_config(cfg,program,False)
    return cfg,program

def handoff():
    # This is our own idle Python wait loop only. Never signal a worker, an R10
    # process or a proposer. The POSIX process handle prevents PID reuse.
    pid=int(Path('logs/controller11-first.pid').read_text())
    check(pid==3468109 and bool(remaining()),'already draining or unexpected pid')
    with contextlib.ExitStack() as stack:
        fd=os.pidfd_open(pid)
        stack.callback(os.close,fd)
        p=Path('/proc')/str(pid)
        check((p/'cwd').resolve()==ROOT and p.stat().st_uid==os.getuid() and
              (p/'cmdline').read_bytes().split(b'\0')[:-1]==
              [b'venv/bin/python',b'-B',b'-u',b'ops/evolve11.py',b'start'] and
              (p/'fd/1').resolve()==ROOT/'logs/train11-first.log' and
              'WAITING FOR R10 DRAIN' in Path('logs/train11-first.log').read_text().splitlines()[-1] and
              not any(ROOT.glob('.generator-*')) and not (p/'task'/str(pid)/'children').read_text().strip(),
              'not the idle controller')
        check(bool(remaining()) and not ex.blocked() and not (ROOT/'runs').exists() and
              not Path('campaign.json').exists(),'no longer waiting')
        signal.pidfd_send_signal(fd,signal.SIGTERM)
    print('RELEASED IDLE WAITER',pid,flush=True)

def main(mode):
    e.setup()
    e.transport_g2.install()
    cfg,program=inspect()
    pin=dict(accepted=digest(cfg),scheduler=hashfiles([Path(__file__).resolve()]),
             old=digest(read(PREV/'validation-cases.json')),max_workers=8,api_slots=4)
    check(gate.SLOTS.count==4 and gate.SLOTS.live==0 and not gate.SLOTS.waiters,'gate')
    if mode=='check':
        active=remaining()
        check(Sharing(active).reserve()<=3,'reserve')
        print('SHARED READY',len(active),pin,flush=True)
        locked('shared11.json',pin)
        return
    check(read('shared11.json')==pin and mode=='start','scheduler drift')
    if not remaining():
        print('No transfer needed, original will start.')
        return
    proof=e.route()
    if not remaining():return
    handoff()
    with open('controller11.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        check(not ex.blocked() and not os.path.lexists('runs') and not Path('campaign.json').exists() and
              cfg['source']==ex.signature() and cfg['harness']==e.code(),'late change')
        s=Sharing(remaining())
        gate.SLOTS.reserved=s.reserve
        ex.run_one=s.run
        locked('shared11-started.json',dict(pin=pin,old_active=sorted(s.initial),pid=os.getpid(),
                                           time=time.time(),proof=proof))
        locked('campaign.json',cfg)
        (ROOT/'runs').mkdir()
        arms={'native':None,'r11':program}
        rows=ex.batch(cfg,'validation',arms)
        summary=ex.report(rows,list(arms),'validation')
        summary['by_benchmark']={b:ex.report([r for r in rows if r['domain']==b],list(arms),'validation')
                                 for b in ('swegym','appworld')}
        locked('evaluation11-results.json',summary)
        save('progress.json',dict(phase='validation',time=time.time(),active=[],waiting=[],
             status='complete' if not summary['missing'] else 'needs_inspection',report=summary))
        print('DONE',summary,flush=True)

if __name__=='__main__':
    os.umask(0o077)
    with open('share11.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try:main(sys.argv[1])
        except Exception:
            save('share11-error-'+str(time.time_ns())+'.json',dict(detail=traceback.format_exc()))
            raise
