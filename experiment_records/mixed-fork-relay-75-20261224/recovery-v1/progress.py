"""Read-only live accounting of 75 logical runs with all attempts retained."""
from pathlib import Path
from collections import Counter
from datetime import datetime, timedelta, timezone
import json,time,sys,os
B=Path(__file__).resolve().parents[1]
R=B/'recovery-v1'
def read(f):return json.loads(f.read_bytes())
def rows(f):
    if not f.is_file():return []
    return [json.loads(z) for z in f.read_bytes().splitlines(keepends=True) if z.endswith(b'\n')]
def stamp():return datetime.now(timezone(timedelta(hours=8))).strftime('%H:%M:%S')
def process(pidfile,entry):
    if not pidfile.is_file():return False
    try:
        p=Path('/proc',str(int(pidfile.read_text())))
        return (p/'cwd').resolve()==B and entry.encode() in (p/'cmdline').read_bytes()
    except (ValueError,OSError):return False
def latest():
    plan=read(B/'design.json');jobs=read(B/'schedule.json');arms=plan['arms']
    assert plan['id']=='f40ca28bff0cf287dcfd1def1d00b013758159e82b003bba819d82244eae1922'
    assert len({j['id'] for j in jobs})==75==len(jobs)
    assert len({(j['task'],j['arm'],j['repeat']) for j in jobs})==75
    stats={a:Counter() for a in arms};fees=Counter();tasks={};models=Counter()
    verdict={};errors=[];faults=[];live=[];calls=Counter();incidents=Counter()
    primary=process(R/'pid','driver.py')
    follow=process(R/'transfer/pid','transfer.py')
    initial=read(R/'interrupted-original.json')['failed']
    batches=[B/'runs']+sorted(f for f in (B/'restarts').iterdir() if f.is_dir() and f.name.isdecimal())
    for j in jobs:
        ident=j['id'];a=j['arm'];s=stats[a];k=(j['task'],j['repeat']);desc=[a,*k]
        ds=[b/ident for b in batches if (b/ident).is_dir()]
        grades=[d for d in ds if (d/'audit/official.json').is_file()]
        if len(grades)>1 or grades and grades[0]!=ds[-1]:faults.append([*desc,'duplicate grade'])
        pending=ident in initial and len(ds)==1
        if ds and (ds[-1]/'reserved.json').exists():
            assert len(ds)==1 and not (ds[-1]/'job.json').exists()
            s['queued']+=1;continue
        if not ds or pending:s['queued']+=1
        for d in ds:
            old=d!=ds[-1] or pending
            if not (d/'job.json').is_file():
                if not old:s['running']+=1
                continue
            job=read(d/'job.json')
            if job!=dict(j,attempt=job['attempt']):faults.append([*desc,'identity'])
            ps=rows(d/'physical.jsonl');ends=[e for e in ps if e['event']!='start']
            opens=Counter(r['uid'] for r in ps if r['event']=='start')
            ends_uid=Counter(r['uid'] for r in ends if r['posted'])
            posted=sum(ends_uid.values())
            if ends_uid-opens:faults.append([*desc,'missing start'])
            n=sum(r.get('tokens',0) for r in ends)
            fee=0
            for v in ends:
                if v['posted']:
                    key=(v['provider'],v['requested'],v.get('returned'),v.get('version'),v.get('snapshot'),
                         v.get('fingerprint'),v['route']['peer'],v.get('echo'))
                    models[key]+=1
                    if v.get('unknown'):fees['unknown']+=1;fees['reserve']+=v['charge']
                    else:fee+=v['charge']
                    t=plan['temperature'][a] if v['role'] in ('solver','agent','main','chat','default','completion') else plan['auxiliary_temperature']
                    if v['requested']!=plan['cfg']['model'] or v['route']['peer']!='offline-peer-10.invalid' or v['route']['fallback'] or v['temperature']!=t or v.get('thinking')!='disabled':
                        faults.append([*desc,'route/profile'])
                if v['event']=='error':
                    incidents['HTTP '+str(v['http']) if v.get('http') not in (200,None) else v.get('error','other')[:45]]+=1
                if v['event']=='ok' and (v['returned']!=plan['cfg']['model'] or v.get('reasoning_present')):
                    faults.append([*desc,'mode'])
            fees['charged_estimate']+=fee;fees['all_tokens']+=n;fees['posted_finished']+=posted
            if any((d/p).is_file() for p in ('engineering.json','audit/official.json')) and opens!=ends_uid:
                faults.append([*desc,'outstanding'])
            if (d/'meter.json').exists() and ((d/'engineering.json').exists() or (d/'audit/official.json').exists()):
                m=read(d/'meter.json')
                if (m['tokens'],m['physical'])!=(n,posted):faults.append([*desc,'meter'])
            if old:
                s['prior_tokens']+=n;s['prior_attempts']+=1
                continue
            calls['active_posts']+=sum((opens-ends_uid).values())
            s['ok']+=sum(v['event']=='ok' for v in ends)
            if (d/'audit/official.json').is_file():
                score=read(d/'audit/official.json')['score']
                if score not in (0,1) or not (d/'solved.json').exists():faults.append([*desc,'grade'])
                if (d/'engineering.json').exists():faults.append([*desc,'grade collision'])
                s['graded']+=1;s['passed']+=score;s['graded_tokens']+=n
                verdict[k,a]=(score,n)
                tasks.setdefault(k[0],{}).setdefault(a,[]).append([k[1],score])
            elif (d/'engineering.json').is_file():
                s['interrupted']+=1;s['interrupted_tokens']+=n
                err=read(d/'engineering.json')['error']
                errors.append([*desc,job['attempt'],err[:30]])
            else:
                s['running']+=1;s['live_tokens']+=n
                stamp0=max(p.stat().st_mtime for p in (d,d/'physical.jsonl',d/'audit/dsh.jsonl',d/'audit/device/tools.jsonl',d/'solved.json',d/'audit/grading.log') if p.exists())
                elapsed=int(time.time()-stamp0)
                rec=[*desc,posted,elapsed,'grade' if (d/'solved.json').exists() else (ps[-1]['event'] if ps else 'init')]
                live.append(rec)
                if elapsed>420:faults.append([*desc,'idle'])
    paired=sorted({k for k,a in verdict if all((k,b) in verdict for b in arms)})
    common=[k for k in paired if all(verdict[k,b][0] for b in arms)]
    for a in arms:
        s=stats[a]
        if sum(s[n] for n in ('queued','running','graded','interrupted'))!=25:faults.append([a,'count'])
        s['paired_pass']=sum(verdict[k,a][0] for k in paired)
        s['paired_tokens']=sum(verdict[k,a][1] for k in paired)
        s['common_tokens']=sum(verdict[k,a][1] for k in common)
    for p in (B,B.parent):
        for n in ('HOLD','STOP','USER-STOP','PAID_START_HOLD','DRAIN'):
            if (p/n).exists():faults.append([str(p/n)])
    if not primary and not (R/'end.json').exists():faults.append(['primary stopped'])
    if not follow and not (R/'transfer/end.json').exists():faults.append(['handoff stopped'])
    return dict(time=stamp(),graded=len(verdict),paired=len(paired),common=len(common),stats=stats,live=live,
             active=calls['active_posts'],incidents=incidents,fees=fees,versions={str(k):v for k,v in models.items()},
             tasks=tasks,primary=primary,follow=follow,interruptions=errors,faults=faults)
def compact(data):
    a=['passed','graded','running','queued','interrupted','ok']
    return dict(t=data['time'],g=data['graded'],arms={k:[s[i] for i in a] for k,s in data['stats'].items()},
       paired=data['paired'],active=data['active'],age=max([e[4] for e in data['live']] or [0]),
       errors=data['incidents'],known=data['fees']['all_tokens'],unknown=data['fees']['unknown'],
       fault=data['faults'][:4],last=data['interruptions'][-1:])
if __name__=='__main__':
    if sys.argv[1:]==['watch']:
        since=last=time.monotonic()
        prev=None
        while True:
            data=latest();now=time.monotonic()
            change=(data['interruptions'],data['faults'],data['primary'],data['follow'])
            if prev!=change or now-last>=240 or now-since>=3600 or data['graded']==75:
                print(json.dumps(compact(data),ensure_ascii=False),flush=True);last=now
                if data['faults'] or prev and change!=prev or now-since>=3600 or data['graded']==75:break
                prev=change
            time.sleep(12)
    else:
        d=latest()
        print(json.dumps(compact(d) if 'brief' in sys.argv else d,ensure_ascii=False))
