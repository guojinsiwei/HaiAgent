"""Read-only audit of actual model responses, arms, identities and tools."""
from dispatch25 import *
def summary(root):
    report={}
    for a in ('ead','delta_v4'):
        folders=[d for d in sorted(root.iterdir())if (d/'job.json').exists() and read(d/'job.json')['arm']==a]
        states=Counter();success=0; usage=Counter();alltemps=[];roles=Counter();resp=Counter();routes=set();workers=set();v4=set()
        counts=Counter();teams=[];failures=[]
        for d in folders:
            j=read(d/'job.json')
            audit=d/'audit'
            if (audit/'identity.json').exists():
                identity=read(audit/'identity.json')
                workers.add((identity['worker'],identity['dsh'],identity['route']['model']))
                v4.add(identity.get('source'))
            state=read(d/'outcome.json') if (d/'outcome.json').exists() else {}
            states[state.get('status','grading'if(d/'solver-end.json').exists()else 'running' if(d/'solver-start.json').exists()else'init')]+=1
            if state.get('score')==1:success+=1
            turns=events(d/'physical.jsonl')
            calls=[x for x in turns if x['event']=='ok']
            for x in turns:
                if x['event']=='start':continue
                if x.get('error'):failures.append([j['task'],x['role'],x['error'][:110]])
                usage.update(attempts=1,reasoning=x.get('reasoning_tokens')or 0,tokens=x.get('tokens')or 0,
                             unknown=int(bool(x.get('unknown'))),reasoning_responses=int(bool(x.get('reasoning_present'))))
            temps=[]
            for x in calls:
                resp[str((x['requested'],x['returned'],x['version'],x['snapshot'],x['fingerprint']))]+=1
                routes.add((x['endpoint'],x['route']['peer']))
                roles[x['role']]+=1
                if x['role']=='solver':temps.append(x['temperature'])
                assert x['temperature']==(curve(x['step'])if a=='ead' and x['role']=='solver'else .3)
            alltemps.append(temps)
            actions=events(audit/'dsh.jsonl')
            n=sum(x.get('type')=='tool_result' and x.get('status')=='completed' for x in actions)
            counts.update(connected=int(len(turns)>0),answered=int(len(calls)>0),acted=int(n>0),actions=n,requests=len(calls))
            teams.append([j['task'],len(calls),n,state.get('score')])
        report[a]=dict(states=dict(states),passed=success,counts=dict(counts),usage=dict(usage),longest=max(alltemps,key=len,default=[])[:11],
            version=dict(resp),roles=dict(roles),endpoints=list(routes),workers=list(workers),delta=list(v4),trials=teams,errors=failures)
    return dict(at=now(),batch=str(root),arms=report)
if __name__=='__main__':
    main=H/'runs' if (H/'campaign.json').is_file() else max(H.glob('canary-*/'),key=lambda d:d.stat().st_mtime)
    r=summary(main)
    print(r['at'],main)
    for arm,info in r['arms'].items():
        print(arm,info['states'],'passed',info['passed'],info['counts'],info['usage'],info['roles'])
        print(info['longest'],info['version'],info['workers'],info['delta'],info['endpoints'])
        if info['errors']:print('errors',len(info['errors']),info['errors'][-3:])
    if main==H/'runs':save(H/'latest.json',r)

