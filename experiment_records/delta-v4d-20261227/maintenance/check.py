"""Read a single consistent-enough v4D snapshot without running a job or changing its state."""
import datetime as dt
import json, time, shutil
from collections import Counter
from pathlib import Path as P

base=P('/EXAMPLE_WORKSPACE/motivation-classics-20261220')
assert base.resolve()==base and P.cwd()==base
ctl=base/'v4d-controller-20261227'
expected={'swe0':'a72c746a966944e73ce148e79603fca0299805dd5ef360123fc55978ada4991f',
          'swe1':'72b07d3383de0be08156baa92ff3f96e368d2d3db00bb93a4de262c5447a6b37',
          'tba':'898e67715397e13bd2050e8f0560853cdb82d9a50037b732207de4cd9214dce1'}
def read(p):return json.loads(p.read_bytes())
def rows(p):
    if p.is_file():
        for l in p.open('rb'):
            if l.endswith(b'\n'):yield json.loads(l)
def age(p):return max(0,int(time.time()-p.stat().st_mtime))
alerts=[]
def issue(*detail): alerts.append('/'.join(map(str,detail)))
a=Counter()
r=Counter()
bench=Counter()
timing=[]
summary={}
holds=('HOLD','PAID_START_HOLD','DRAIN','USER-STOP','STOP')
now=dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec='seconds')
disk=shutil.disk_usage(base).free>>30
if disk<64:issue('low disk',disk)
total=0
for label,h in expected.items():
    b=base/('v4d-'+label+'-20261227')
    assert b.resolve()==b
    state=read(b/'state.json')
    plan=read(b/'backend-plan.json')
    start=read(b/'started.json')
    assert state['plan']==start['plan']==plan['id']==h and plan['v4']=='7a6bb7b30210f976fd4a775a1048133594f95551e1b1bfd68de3163fd636afa8'
    for parent in (b,ctl,base):
        for name in holds:
            if (parent/name).exists():issue(parent.name,name)
    proc=P('/proc')/str(start['pid'])
    running=state['running']
    if state['phase']=='running':
        if not proc.exists() or (proc/'cwd').resolve()!=b or b'v4d-controller-20261227/run.py' not in (proc/'cmdline').read_bytes():issue(label,'scheduler gone')
        if age(b/'state.json')>75:issue(label,'scheduler stale')
        if state['waiting'] and len(running)<state['workers']:issue(label,'underfilled')
    if state['phase'] not in ('complete','running'):issue(label,state['phase'])
    if len(running)+state['waiting']+state['graded']+len(state['review'])!=50:issue(label,'unexpected scheduling count')
    points={p['id']:p for p in plan['points']}
    grades={}
    retries=Counter()
    live_retry=set()
    repair=ctl/'maintenance-1816'/(label+'.started.json')
    repair_slots=set()
    if repair.is_file():
        recovery=read(repair)
        assert recovery['plan']==h
        repair_slots={(task,n):prior for task,n,prior in recovery['previous']}
    for d in (b/'runs').glob('*/*/delta_v4/attempt-*'):
        pid=d.parents[2].name
        n=int(d.parents[1].name)
        point=points[pid]
        name=point['task']
        k=(pid,n)
        assert 0<=n<plan['repeats']
        tag=label+':'+name+'#'+str(n)
        f=d/'physical.jsonl'
        grade=d/'official.json'
        replaced=(name,n) in repair_slots and d.name=='attempt-01' and read(d/'job.json')['id']==repair_slots[name,n]
        live=[name,n] in running and not grade.exists()
        if d.name=='attempt-02' and (name,n) in repair_slots and not grade.exists() and not (d/'interruption.json').exists() and not (d/'assessment-error.json').exists():
            proc=P('/proc')/str(recovery['pid'])
            if not proc.exists() or (proc/'cwd').resolve()!=b or b'maintenance-1816/retry_three.py' not in (proc/'cmdline').read_bytes():issue(label,'recovery gone')
            live_retry.add(k)
            live=True
        graded=grade.exists()
        if graded:
            o=read(grade)
            m=read(d/'meter.json')
            if k in grades:issue(tag,'duplicate')
            grades[k]=o['score']
            if (o['plan'],o['task'],o['method'],o['repeat'],o['point'])!=(h,name,'delta_v4d',n,pid) or o['score'] not in (0,1):issue(tag,'wrong result')
            if o['tokens']!=m['tokens'] or m.get('failed') or m['solver']>200 or m['physical']>400:issue(tag,'meter mismatch')
            if o.get('termination')=='LimitsExceeded':r['limit '+str(m.get('limit'))]+=1
            if label!='tba':
                original=read(b/'points'/pid/'prior.json')
                if o['status']!='graded' or sum(o['tests']['FAIL_TO_PASS'])==0:issue(tag,'no target checks')
                if any(sum(o['tests'][kind])!=sum(original['tests'][kind]) for kind in ('FAIL_TO_PASS','PASS_TO_PASS')):issue(tag,'test count changed')
                if o['score']!=int(o['tests']['FAIL_TO_PASS'][1]==o['tests']['PASS_TO_PASS'][1]==0):issue(tag,'check grade')
                if name.endswith('pylint-4661') and o.get('dependency_sha256')!='83df6cdac5e19ef4c49bbf688f86d62344e86a973efd298a28d5ef3971e45627':issue(tag,'dependency')
            elif o['benchmark']=='tb21':
                t=o['tests']
                if not t['passed']+t['failed'] or t['pending'] or t['other']:issue(tag,'verifier result needs review')
            elif not o.get('total_count'):issue(tag,'missing checks')
            bench[o['benchmark']]+=1
            bench[o['benchmark']+' pass']+=o['score']
        elif (d/'assessment-error.json').exists() or (d/'interruption.json').exists():
            retries[k]+=1
        if live:
            paths=[d,f,d/'audit/dsh.jsonl',d/'audit/device/tools.jsonl',d/'solved.json',d/'meter.json',d/'grades']
            quiet=min(age(x) for x in paths if x.exists())
            timing.append(quiet)
            if quiet>300:issue(tag,'no recent progress',quiet)
        done=0
        tokens=0
        outstanding=set()
        for x in rows(f):
            if x['event']=='start':
                outstanding.add(x['uid'])
                continue
            if x.get('posted'):
                if x['uid'] not in outstanding:issue(tag,'missing reserve')
                outstanding.discard(x['uid'])
                if replaced and x.get('unknown') and x.get('error')=='The read operation timed out' and x.get('charge')==x.get('reserve'):
                    r['archived_timeout']+=1
                    done+=1
                    continue
                if x.get('http')!=200 or not x.get('done') or x.get('unknown'):issue(tag,'request',x.get('http'),x.get('error'))
                if x.get('requested')!=x.get('returned') or x.get('returned')!='deepseek-flash' or x.get('fingerprint')!='73542ed2c8053d571c85d712aa4ac397':issue(tag,'model')
                if x.get('route',{}).get('peer')!='offline-peer-8.invalid' or x['route'].get('fallback') is not False:issue(tag,'route')
                if not x.get('request_id') or not x.get('tokens'):issue(tag,'usage')
            if x.get('error'):r['responses '+str(x['error'])[:40]]+=1
            done+=1
            tokens+=x.get('tokens',0) or 0
        if graded and (outstanding or tokens!=m['tokens'] or done!=m['physical']):issue(tag,'request total')
        r['finished_requests']+=done
        r['tokens']+=tokens
        r['pending_request']+=len(outstanding)
        if not live and outstanding and age(f)>90:issue(tag,'unresolved request')
        for log in (d/'audit/device/kz').glob('*.jsonl'):
            for line in log.open('rb'):
                if b'semantic_initial_selection' not in line or not line.endswith(b'\n'):continue
                x=json.loads(line)
                if x.get('event')!='semantic_initial_selection':continue
                a['selected']+=1
                a['multiple']+=int(len(x['options'])>1)
                a['different']+=int(x['selected']!=x['recommended'])
                break
    for k in retries:
        if k not in grades and k not in live_retry:issue(label,points[k[0]]['task'],k[1],'review')
    extra=sum(1 for pid,n in grades if (points[pid]['task'],n) in repair_slots)
    if abs(len(grades)-state['graded']-extra)>len(running):issue(label,'score count')
    for task,n in state['review']:
        if not any(points[k[0]]['task']==task and k[1]==n for k in list(grades)+list(live_retry)):issue(label,task,n,'missing')
    missing=len(state['review'])-extra-len(live_retry)
    if not missing and state['phase']=='needs_review' and len(grades)+len(live_retry)==50:
        alerts.remove(label+'/needs_review')
    total+=len(grades)
    summary[label]=dict(phase=state['phase'] if state['phase']!='needs_review' or missing else ('recovering' if live_retry else 'complete'),live=len(running)+len(live_retry),wait=state['waiting'],graded=len(grades),passed=sum(grades.values()),ungraded=missing)
print(json.dumps(dict(at=now,total=total,shards=summary,benches=bench,requests=r,initial=a,freeGiB=disk,max_idle=max(timing or [0]),alerts=list(dict.fromkeys(alerts))[:20])),flush=True)
