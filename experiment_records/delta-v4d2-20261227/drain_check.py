"""Observe the existing 8 jobs. Never start or retry a job.
Usage on example-host at the experiment root: python3 -Bu - [seconds] [--seal]
With --seal write a final stop receipt only after all schedulers exit.
"""
import datetime as dt, fcntl, time, json, sys
from pathlib import Path
R=Path.cwd()
assert R==Path('/EXAMPLE_WORKSPACE/motivation-classics-20261220')
C=R/'v4d2-controller-20261227'
M=C/'diagnostics/user-drain-2145'
def read(f):return json.loads(f.read_bytes())
def write(f,data):
    with f.open('x') as h:json.dump(data,h,sort_keys=True,indent=2)
def now():return dt.datetime.now().astimezone().isoformat(timespec='seconds')
req=read(M/'request.json')
t0=dt.datetime.fromisoformat(req['at']).timestamp()
def sample():
    result=dict(at=now(),cut=req['at'],scored=0,passed=0,running=0,never_started=0,
                attempts_after_cut=0,ungraded=[],inflight={},shards={},schedulers=0)
    for label,identity in req['plans'].items():
        d=R/('v4d2-'+label+'-20261227')
        assert d.resolve()==d
        stage=read(d/'backend-plan.json')
        st=read(d/'state.json')
        before=read(M/(label+'-before.json'))
        reservations=read(M/(label+'-reserved.json'))
        assert before['plan']==st['plan']==stage['id']==identity
        points={pt['id']:pt['task'] for pt in stage['points']}
        skip={(x['point'],x['repeat']):x for x in reservations}
        assert len(skip)==before['waiting']
        result['never_started']+=len(skip)
        pid=st.get('resume_pid',read(d/'started.json')['pid'])
        alive=(Path('/proc')/str(pid)/'cwd').resolve()==d
        result['schedulers']+=int(alive)
        result['running']+=len(st['running'])
        waiting=graded=passed=0
        for k in stage['jobs']:
            pt,n=k['point'],k['repeat']
            task=points[pt]
            base=d/'runs'/pt/str(n)/'delta_v4'
            assert base.resolve()==base
            if (pt,n) in skip:
                assert base.is_file() and read(base)==skip[pt,n] and [task,n] not in before['running']
                waiting+=1
                continue
            trials=sorted(base.glob('attempt-*'))
            assert trials
            result['attempts_after_cut']+=sum((p/'job.json').stat().st_mtime>t0 for p in trials)
            g=list(base.glob('attempt-*/official.json'))
            assert len(g)<=1
            trial=trials[-1];score=None
            if g:
                x=read(g[0])
                assert (x['plan'],x['task'],x['repeat'],x['point'],x['method'])==(identity,task,n,pt,'delta_v4d2')
                score=x['score'];graded+=1;passed+=score
            elif [task,n] not in st['running']:
                result['ungraded'].append([task,n])
            if [task,n] in before['running']:
                data=dict(score=score,active=[task,n] in st['running'])
                if data['active']:
                    f=trial/'physical.jsonl'
                    rows=[json.loads(l) for l in f.open('rb') if l.endswith(b'\n')]
                    data.update(step=rows[-1]['step'],idle=round(time.time()-max(x.stat().st_mtime
                        for x in (trial,f,trial/'audit/dsh.jsonl',trial/'meter.json',trial/'grades') if x.exists())))
                result['inflight'][task+'#'+str(n)]=data
        result['scored']+=graded;result['passed']+=passed
        result['shards'][label]=dict(scored=graded,passed=passed,never_started=waiting,running=len(st['running']),
            pid_alive=alive,pending=st['waiting'],guarded_review=sum([x['task'],x['repeat']] in st['review'] for x in reservations))
    assert len(result['inflight'])==8 and result['never_started']==33
    return result
def finished(r):
    return not r['running'] and not r['schedulers']
def seal():
    locks=[]
    for label in req['plans']:
        d=R/('v4d2-'+label+'-20261227')
        f=(d/'campaign.lock').open('rb')
        fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        locks.append(f)
    r=sample()
    assert finished(r) and not r['attempts_after_cut'] and r['scored']+len(r['ungraded'])==67
    active=[]
    for label in req['plans']:
        d=R/('v4d2-'+label+'-20261227')
        for f in (d/'runs').glob('*/*/*/*/physical.jsonl'):
            reqs={}
            for line in f.open('rb'):
                x=json.loads(line)
                reqs[x['uid']]=x['event']
            if 'start' in reqs.values():active.append(str(f.relative_to(R)))
    r['pending_request_dirs']=active
    assert not active
    r['status']='user-stopped'
    r['reason']='No additional jobs or retries after 21:45:38. Reserved paths are unstarted slots, not runs or failures.'
    for d in [C]+[R/('v4d2-'+label+'-20261227') for label in req['plans']]:
        marker=d/'USER-STOP'
        if not marker.exists():write(marker,req)
        assert read(marker)==req
    target=M/'stop-verified.json'
    if not target.exists():write(target,r)
    return r
duration=int(sys.argv[1]) if len(sys.argv)>1 else 0
start=time.monotonic()
last=None
while True:
    r=sample()
    if finished(r) and '--seal' in sys.argv:r=seal()
    if finished(r) or time.monotonic()-start>=duration or r['attempts_after_cut']:
        print(json.dumps(r,separators=(',',':')),flush=True)
        break
    key=(r['running'],r['scored'],r['schedulers'])
    if key!=last:
        print(r['at'],key,'ungraded',r['ungraded'],'slots',[(k,v.get('step')) for k,v in r['inflight'].items() if v['active']],flush=True)
        last=key
    time.sleep(22)
