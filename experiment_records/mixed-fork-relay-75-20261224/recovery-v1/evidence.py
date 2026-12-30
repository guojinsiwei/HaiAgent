"""One fresh branch for confirmed empty HTTP 400 or exhausted mode rejections.
Runs strictly after the normal queue and exact-body handoff, never replays a missing receipt.
"""
from datetime import datetime
import time, os, sys, fcntl
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor,as_completed
import settled as s
from driver import B, R, PLAN, g, dispatch, repair, host, read, verify, save, sha, log, now, require
BASE=R/'cold'
MESSAGE='HTTP 400 Invalid request. Check the model, parameters and account permissions.'
def empty400(r):
    return (r.get('provider')=='RelayCore' and r.get('posted') is True and r.get('unknown') is True
        and r.get('event')=='error' and r.get('http')==400 and r.get('stream') is True
        and r.get('error','').split('（',1)[0].strip()==MESSAGE
        and r.get('request_id') and r.get('charge')==r.get('reserve') and r['reserve']>0
        and r.get('endpoint')=='https://relay.example.invalid/v1/chat/completions'
        and (r.get('route') or {}).get('peer')=='offline-peer-10.invalid' and r['route']['fallback'] is False
        and r.get('requested')==g.CFG['model'] and r.get('group')==g.CFG['group']
        and not any(r.get(k) for k in ('completion_id','returned','usage','tokens','reply_sha','toolnames',
            'first_content_s','done','reasoning_bytes','reasoning_present','finish_reason')))
def http_proof(j,d):
    records=host.lines(d/'physical.jsonl');last=records[-1]
    m=read(d/'meter.json')
    require(empty400(last) and m['failed'] and not m['offline'] and not m['limit']
      and m['error']==last['error']==read(d/'engineering.json')['error'],'different failure')
    require(len(records)==m['physical']*2 and len({r['uid'] for r in records})==m['physical'],'partial receipt')
    known=0
    for i,(x,y) in enumerate(zip(records[::2],records[1::2]),1):
        require(x['event']=='start' and x['uid']==y['uid'] and x['body_sha']==y['body_sha']
         and y['physical']==i and y['attempt']==j['attempt'] and y['plan']==PLAN and y['trial']==j['id']
         and y['arm']==j['arm'] and y['repeat']==j['repeat'] and y['task']==j['task'],'unrelated charge')
        t=g.TEMPS[j['arm']] if y['role'] in g.SOLVER else g.AUX
        require(y['temperature']==t and y['thinking']=='disabled','profile mismatch')
        if i==m['physical']:break
        require(y['posted'] and y['http']==200 and y['done'] and not y['unknown'] and y['tokens']>0
          and y['route']['peer']=='offline-peer-10.invalid' and not y['route']['fallback']
          and y['returned']==y['requested']==g.CFG['model']
          and ((y['event']=='ok' and not y['reasoning_present']) or repair.recoverable(y,t)),'other fault')
        known+=y['tokens']
    require(m['tokens']==known and abs(sum(x['charge'] for x in records[1::2])-m['spent'])<1e-6,'prior accounting')
    return dict(kind='empty_http_400',uid=last['uid'],request_id=last['request_id'],
                unknown_reserve=last['reserve'],known_tokens=known,ledger=sha((d/'physical.jsonl').read_bytes()))
def audit(jobs,strict):
    initial=read(R/'interrupted-original.json')['failed']
    work=[];later={};manual=[]
    for p,j in jobs:
        a=2 if j['id'] in initial else 1
        folders=s.paths(j);d=folders[a-1]
        require(all(x.resolve()==x for x in folders),'link in path')
        for x in folders:
            for y in host.lines(x/'physical.jsonl'):
                if y['event']=='ok' and not y['reasoning_present'] and y['returned']==g.CFG['model']:
                    key=(j['arm'],y['role'])
                    later[key]=max(later.get(key,''),y['finished'])
        if any(x.exists() for x in folders[a:]):continue
        if any((x/n).exists() for x in folders for n in ('solved.json','result.json','audit/official.json','user-stop.json')):continue
        if not (d/'engineering.json').exists():continue
        try:
            jj=dict(j,attempt=a)
            require(read(d/'job.json')==jj and read(d/'audit/exit.json')['rc']==1,'not terminal')
            error=read(d/'engineering.json')['error']
            require(read(d/'audit/provider-stop.json')['reason']==error,'not provider stop')
            if error==s.ERROR:
                proof=s.eligible(jj,d);proof['kind']='rejected_thinking'
            else:proof=http_proof(jj,d)
            last=host.lines(d/'physical.jsonl')[-1]
            proof.update(job=j['id'],role=last['role'],ended=last['finished'],task=j['task'],arm=j['arm'],repeat=j['repeat'])
            work.append((folders[a].parent,p,dict(j,attempt=a+1),proof))
        except Exception as e:manual.append([j['task'],j['arm'],j['repeat'],str(e)[:60]])
    recovered=[]
    for record in work:
        v=record[-1]
        recovery=later.get((v['arm'],v['role']),'')>v['ended']
        if recovery:recovered.append(record)
        elif strict:manual.append([v['task'],v['arm'],v['repeat'],'no later valid reply'])
    print(now(),'verified',[(x['task'],x['arm'],x['repeat'],x['kind']) for *_,x in work],
       'confirmed transport recovery',len(recovered),'review',manual,flush=True)
    return recovered
