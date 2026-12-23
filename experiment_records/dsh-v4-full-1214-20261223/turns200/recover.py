"""Scoped 200-turn recovery for surf3. Keep the sealed release and every attempt."""
import collections, os, sys, threading, time, tempfile
from pathlib import Path
import continue200 as cap
from guard import B,D,PLAN
import dispatch as ds
import fork_gate as g
import host, route
from preflight import job
from pinned import read,save,require,serial,sha,locks,prepare,require_mini_off,now
from wire import log

REPAIRS=D/'repair-manifest.json'
BASE_CALL, HALT=g._call,g._halt
BASE_INSPECT=ds.inspect
event_log=D/'recovery.jsonl'
approved={}
def generic_rejection(row):
    # HTTP 400 with a generic permissions envelope affected multiple roles at once.
    # Space out other calls without duplicating a rejected request with unknown billing.
    return (row.get('http')==400 and row.get('posted') and
            (row.get('error') or '').startswith('HTTP 400 Invalid request. Check the model, parameters and account permissions.')
            and not any(row.get(k) for k in ('usage','completion_id','reply_sha','returned')))

def eligible(row):
    return (row.get('http') in (502,503,504) and row.get('posted') and
            row.get('error','').startswith('HTTP '+str(row['http'])+' ') and
            not row.get('usage') and not row.get('completion_id') and not row.get('reply_sha'))

class Backoff:
    """Single admission during a relay outage, normal 4-way admission when healthy."""
    def __init__(self,delays=(12,35,90)):
        self.cv=threading.Condition()
        self.delays=delays
        self.until=0.
        self.failures=0
        self.testing=False
    def enter(self,state):
        with self.cv:
            while True:
                require(not g.held(),'on hold')
                left=state['deadline']-time.monotonic()
                if left<=0:raise g.Limit('wall')
                if not self.failures:return False
                wait=self.until-time.monotonic()
                if not self.testing and wait<=0:
                    self.testing=True
                    return True
                self.cv.wait(min(left,2.,max(.1,wait) if not self.testing else 2.))
    def exit(self,test,failed):
        with self.cv:
            if test:self.testing=False
            if failed:
                if test or not self.failures:
                    self.failures+=1
                    self.until=time.monotonic()+self.delays[min(self.failures,len(self.delays))-1]
            elif test:
                self.failures=0
                self.until=0.
            self.cv.notify_all()
backoff=Backoff()

def scoped_halt(why,row=None):
    # The transport already booked its full reserve for a posted error without usage.
    if why=='provider-unavailable' and row and eligible(row):return
    return HALT(why,row)

def resilient(directory,state,meta,msg):
    digest=None
    for n in range(4):
        test=backoff.enter(state)
        try:
            result,r=BASE_CALL(directory,state,dict(meta,relay_attempt=n+1),msg)
        except BaseException:
            backoff.exit(test,True)
            raise
        retry=bool(not result and eligible(r))
        rejected=bool(not result and generic_rejection(r))
        backoff.exit(test,retry or rejected)
        if rejected:
            log(event_log,dict(event='relay_rejection_backoff',at=now(),uid=r['uid'],branch=meta.get('branch'),
                role=meta['role'],logical=meta['logical'],request_id=r.get('request_id'),charge=r.get('charge')))
            return result,r
        if digest is None:digest=r['body_sha']
        require(digest==r['body_sha'],'transport payload changed')
        if not retry:return result,r
        if n==3:
            HALT('provider-unavailable',r)
            return result,r
        if meta['phase']=='formal':
            log(directory/'audit/host-ledger.jsonl',dict(meta,event='error',uid=r['uid'],time=now(),
                relay_attempt=n+1,error=r.get('error'),spent=state['spent'],posted=r['posted'],tokens=r.get('tokens')))
        log(event_log,dict(at=now(),event='retry_same_request',branch=meta.get('branch'),role=meta['role'],
            logical=meta['logical'],uid=r['uid'],http=r['http'],attempt=n+1))
    raise AssertionError('unreachable')

def checked_inspect(j):
    # Only the failures explicitly verified at the original cutover receive an extra attempt.
    auth=approved.get(tuple(j))
    if not auth:return BASE_INSPECT(j)
    p=ds.dest(j)
    attempts=sorted(p.glob('attempt-*'))
    require(len(auth)<=len(attempts)<=len(auth)+1,'unexpected repair count')
    for n,d in enumerate(attempts,1):
        require(not d.is_symlink() and d.name==f'attempt-{n:02d}' and
                read(d/'job.json')==job(ds.plan,j,'formal',n),'repair identity')
        if n<=len(auth):
            require(not (d/'official.json').exists() and not (d/'solved.json').exists() and
                    sha((d/'interruption.json').read_bytes())==auth[n-1],'superseded attempt changed')
            continue
        if (d/'official.json').exists():
            v=read(d/'official.json')
            require(v['plan']==PLAN and [v['point'],v['repeat'],v['arm']]==j and
                    v['patch_sha256']==sha((d/'workspace.diff').read_bytes()) and v['score'] in (0,1),'bad grade')
            return 'graded',v['score']
        if (d/'solved.json').exists():
            return ('failed',None) if (d/'assessment-error.json').exists() else ('grade',d)
        require((d/'interruption.json').is_file(),'repair still open')
        return 'failed',None
    return 'new',len(auth)+1

def setup():
    global approved
    cap.validate()
    plan,ds.mem=prepare()
    ds.plan=plan
    ds.points={x['id']:x for x in plan['points']}
    ds.carried={tuple(t['job']):t['score'] for t in plan['inherited']}
    proof=read(B/'offline-check.json')
    ds.observations={x['point']:x['observations'] for x in proof['checks'] if x['arms']==list(ds.ARMS)}
    require(proof['verified']==PLAN and set(ds.observations)==set(ds.points) and not proof['paid'],'invalid proof')
    g.initialize(plan)
    if not REPAIRS.exists():
        fixes=[]
        for j in plan['jobs']:
            stage,v=BASE_INSPECT(j)
            if stage=='graded':continue
            p=ds.dest(j)
            old=sorted(p.glob('attempt-*'))
            if not old:continue
            hashes=[]
            for d in old:
                e=read(d/'interruption.json')
                require(e['job']==j and e['stage']=='solve' and not (d/'official.json').exists(),'not an interruption')
                byuid={x['uid']:x for x in host.lines(d/'physical.jsonl')}
                require(all(x['event']!='start' and x['plan']==PLAN for x in byuid.values()),'pending API request')
                if e['error']=='not completed':
                    last=list(byuid.values())[-1]
                    require(last['role']=='compaction' and last['step']>=200 and last['error']=='not completed'
                        and last['usage']['completion_tokens']==last['max_tokens']==16384,'unexpected truncation')
                else:
                    require(e['hold']=='provider-unavailable' and
                            (e['error']=='on hold' or e['error'].startswith('HTTP 502')),'other failure')
                hashes.append(sha((d/'interruption.json').read_bytes()))
            fixes.append(dict(job=j,interruptions=hashes))
        require(len(fixes)==9 and len(ds.carried)+len(list((B/'runs').glob('*/*/*/attempt-*/official.json')))==43,'roster changed')
        save(REPAIRS,dict(plan=PLAN,created=now(),turns=200,jobs=fixes))
    fix=read(REPAIRS)
    require(fix['plan']==PLAN and fix['turns']==200 and len(fix['jobs'])==9,'wrong manifest')
    approved={tuple(x['job']):x['interruptions'] for x in fix['jobs']}
    import truncation
    truncation.load(sys.modules[__name__],plan,approved)
    ds.inspect=checked_inspect
    g._respond=cap.capped
    host.end_reason=cap.reason
    g._halt=scoped_halt
    g._call=resilient
    return collections.Counter(ds.inspect(j)[0] for j in plan['jobs'])

def check_line():
    c,proof=route.connect()
    c.close()
    require(len(proof['origins'])==2 and not proof.get('fallback') and all(x['country'] in ('CN','GB') for x in proof['origins']),'route')
    log(event_log,dict(at=now(),event='tls',peer=proof['peer'],cities=[x['city'] for x in proof['origins']]))
    print('verified TLS',proof['peer'],flush=True)

def resume():
    handles=locks()
    require_mini_off()
    prior=read(B/'state.json')
    require(prior['plan']==PLAN and not prior['active'] and prior['phase'] in ('paused','needs_review','checking_provider','waiting_for_provider'),'not idle')
    counts=setup()
    print('validated',counts,flush=True)
    if counts['grade']+counts['new']==0:return
    if sys.argv[1:]==['--check']:return
    require(sys.argv[1:]==['--run'],'bad mode')
    check_line()
    require_mini_off()
    marker=B/'HOLD'
    if marker.exists():
        h=read(marker)
        require(h['reason']=='provider-unavailable' and h['plan']==PLAN and h.get('http') in (502,503,504)
                and not (B.parent/'HOLD').exists(),'manual review needed')
        require(read(marker)==h,'hold changed')
        marker.rename(B/('provider-outage-'+str(time.time_ns())+'.json'))
    require(not g.held(),'another stop')
    (B/'dispatch.pid').write_text(str(os.getpid())+'\n')
    ds.snapshot('checking_provider',active=[],prior_counts=counts)
    try:
        # Two successful tool responses are required before a new batch can run.
        for i in range(2):
            if i: time.sleep(8)
            if g.held() or not g.probe():
                ds.snapshot('paused',active=[],reason='probe failed')
                return
        require_mini_off()
        ds.emit(event='provider_ready',policy='turns200/recover.py',prior_counts=counts,turns=200,
                repair_jobs=len(approved),script_sha=sha(Path(__file__).read_bytes()))
        ds.dispatch()
    except Exception as exc:
        ds.snapshot('needs_review',active=[],error=ds.redact(exc)[:240])
        raise

if __name__=='__main__':
    assert __debug__
    os.umask(0o077)
    resume()
