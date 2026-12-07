"""Read-only unique-task census across the authorized 50+50 experiment lineage."""
from pathlib import Path
import collections,datetime,json,sys,time
P=Path('/data/share/lizh639');N=P/'kam-yz-engineering-rerun-20261029'
sys.path.insert(0,str(N));from dispatch import read,live,foreign_live
roots=[P/n for n in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name]]
jobs=read(N/'jobs.json');rows=[]
for i,j in enumerate(jobs):
    attempts=[]
    for root in roots:
        q=read(root/'queue-state.json').get('rows',{}).get(str(i))
        d=root/'environments'/j['benchmark']/'runs/suz'/j['task'];v=read(d/'result.json');dep=read(d/'deployment.json')
        if not q and not d.exists():continue
        counts=collections.Counter();errors=collections.Counter()
        for filename in ['agent.jsonl','transport-events.jsonl']:
            f=d/filename
            if f.exists():
                for line in f.read_text(errors='replace').splitlines():
                    try:e=json.loads(line)
                    except ValueError:continue
                    typ=e.get('event',e.get('phase'));counts[typ]+=1
                    if typ in ['role_protocol_rejected','solver_protocol_rejected','hld_critic_protocol_exit','network_error','response_error','recovery_stopped']:
                        errors[typ+': '+str(e.get('reason',e.get('error','')))[:600]]+=1
        attempts.append({'root':root.name,'queue':q,'live':bool(q and live(q)),
          'score':v.get('official_score'),'result':v,'deployment':{k:dep[k] for k in ['stage','error','worker','trial_name','setup_phase'] if k in dep},
          'events':dict(counts),'errors':dict(errors),'directory':str(d)})
    passed=[a for a in attempts if isinstance(a['score'],(int,float)) and a['score']>=1]
    latest=attempts[-1] if attempts else {};scored=[a for a in attempts if isinstance(a['score'],(int,float))]
    if passed:state='passed'
    elif latest.get('live'):state='active'
    elif latest.get('queue',{}).get('stage') in ['pending','budget_held']:state=latest['queue']['stage']
    elif latest.get('queue',{}).get('stage')=='engineering_failure' or latest.get('deployment',{}).get('error'):state='engineering_failure'
    elif scored:state='scored_fail'
    else:state='uncovered'
    rows.append({'job':i,**j,'state':state,'latest':latest.get('root'),'attempts':attempts})
summary={b:{'total':sum(r['benchmark']==b for r in rows),**dict(collections.Counter(r['state'] for r in rows if r['benchmark']==b))} for b in ['osworld','webarena_verified']}
v={'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'summary':summary,'rows':rows,'new_status':read(N/'status.json')}
(N/'history/audit-100-latest.json').write_text(json.dumps(v,indent=2))
print(json.dumps({k:v[k] for k in ['checked_at','summary','new_status']}))
print(json.dumps({'failures':[r for r in rows if r['state'] in ['engineering_failure','uncovered']]}))
