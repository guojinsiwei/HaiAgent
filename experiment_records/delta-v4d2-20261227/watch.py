"""Read a single consistent-enough v4D2 snapshot without running a job or changing its state."""
import datetime as dt
import json, time, shutil
from collections import Counter
from pathlib import Path as P

base=P('/EXAMPLE_WORKSPACE/motivation-classics-20261220')
assert base.resolve()==base and P.cwd()==base
ctl=base/'v4d2-controller-20261227'
expected={'swe0':'eba9da920e93c46b98c2147eacb02970c334dc44c57e9f706864adc2cd358e2c',
          'swe1':'14b7c8d96900e1bd8151358ec859cd406c1e235536cf5626e787355ec1a9ce41',
          'tba':'438055ba0a268bc82d0f84bbef674ab73995ed589845a472cc32d87284c4cead'}
def read(p):return json.loads(p.read_bytes())
def rows(p):
    if p.is_file():
        for l in p.open('rb'):
            if l.endswith(b'\n'):yield json.loads(l)
def age(p):return max(0,int(time.time()-p.stat().st_mtime))
import sys
def sample():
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
        b=base/('v4d2-'+label+'-20261227')
        assert b.resolve()==b
        state=read(b/'state.json')
        plan=read(b/'backend-plan.json')
        start=read(b/'started.json')
        assert state['plan']==start['plan']==plan['id']==h and plan['v4']=='190fd87c42bd26c312b5a39116adc9b1a76cb67b825ecbd557f4363936985b3d'
        for parent in (b,ctl,base):
            for name in holds:
                if (parent/name).exists():issue(parent.name,name)
        proc=P('/proc')/str(state.get('resume_pid',start['pid']))
        running=state['running']
        if state['phase']=='running':
            if not proc.exists() or (proc/'cwd').resolve()!=b or b'v4d2-controller-20261227/' not in (proc/'cmdline').read_bytes():issue(label,'scheduler gone')
            if age(b/'state.json')>75:issue(label,'scheduler stale')
            if state['waiting'] and len(running)<state['workers']:issue(label,'underfilled')
        if state['phase'] not in ('complete','running'):issue(label,state['phase'])
        if len(running)+state['waiting']+state['graded']+len(state['review'])!=len(plan['jobs']):issue(label,'unexpected scheduling count')
        points={p['id']:p for p in plan['points']}
        grades={}
        retries=Counter()
        slots={(j['point'],j['repeat']) for j in plan['jobs']}
        assert len(slots)==len(plan['jobs'])==state['total']==(50 if label=='tba' else 25)
        attempted=set()
        live_slots=set()
        for d in sorted((b/'runs').glob('*/*/delta_v4/attempt-*')):
            pid=d.parents[2].name
            n=int(d.parents[1].name)
            point=points[pid]
            name=point['task']
            k=(pid,n)
            assert k in slots and d==d.resolve()
            tag=label+':'+name+'#'+str(n)
            attempted.add(k)
            f=d/'physical.jsonl'
            grade=d/'official.json'
            live=[name,n] in running and not grade.exists() and not any((d/x).exists() for x in ('interruption.json','assessment-error.json'))
            if live:
                if k in live_slots:issue(tag,'duplicate live')
                live_slots.add(k)
            replaced=False
            graded=grade.exists()
            if graded:
                o=read(grade)
                m=read(d/'meter.json')
                if k in grades:issue(tag,'duplicate')
                grades[k]=o['score']
                if (o['plan'],o['task'],o['method'],o['repeat'],o['point'])!=(h,name,'delta_v4d2',n,pid) or o['score'] not in (0,1):issue(tag,'wrong result')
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
                    if x.get('version') or x.get('snapshot'):r['version_returned']+=1
                    if x.get('route',{}).get('fallback') or len((x.get('route') or {}).get('origins',[]))!=2:issue(tag,'origins')
                    if x.get('temperature')!=(1.2 if x.get('role') in ('solver','agent','main','chat','default','completion') else 0.3):issue(tag,'temperature')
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
                    if b'semantic_initial_selection' not in line[:400] or not line.endswith(b'\n'):continue
                    x=json.loads(line)
                    if x.get('event')!='semantic_initial_selection':continue
                    if x.get('algorithm')!='v4d2.initial.1':issue(tag,'selector mismatch')
                    if (d/'interruption.json').exists():break
                    a['selected']+=1
                    a['multiple']+=int(len(x['options'])>1)
                    a['different']+=int(x['selected']!=x['recommended'])
                    break
        for k in retries:
            if k not in grades and k not in live_slots:issue(label,points[k[0]]['task'],k[1],'missing')
        if state['review']:issue(label,'review',state['review'][:4])
        if len(grades)<state['graded'] or len(grades)>state['graded']+len(running):issue(label,'score count')
        if set(grades)&live_slots:issue(label,'graded in flight')
        if state['phase']=='complete' and (set(grades)!=slots or running):issue(label,'incomplete')
        total+=len(grades)
        summary[label]=[len(grades),sum(grades.values()),len(running),state['waiting'],len(state['review'])]
    return dict(at=now,total=total,shards=summary,benches=bench,requests=r,initial=a,freeGiB=disk,max_idle=max(timing or [0]),alerts=list(dict.fromkeys(alerts))[:20])
def watch(seconds):
    start=time.monotonic()
    last=None
    while True:
        snap=sample()
        if snap['alerts'] or snap['total']==100 or time.monotonic()-start>=seconds:
            print(json.dumps(snap,separators=(',',':')),flush=True)
            return
        if last is None or snap['total']//5!=last//5:
            print(snap['at'],snap['total'],snap['shards'],'idle',snap['max_idle'],flush=True)
        last=snap['total']
        time.sleep(min(45,max(1,seconds-time.monotonic()+start)))
if __name__=='__main__':
    watch(int(sys.argv[1]) if len(sys.argv)>1 else 0)
