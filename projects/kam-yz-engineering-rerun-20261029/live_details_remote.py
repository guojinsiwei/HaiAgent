from pathlib import Path
import collections,datetime,json,sqlite3,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');P=N.parent
sys.path.insert(0,str(N));from dispatch import read,live
jobs=read(N/'jobs.json');rows=read(N/'queue-state.json')['rows'];active=[];held=[]
roots=[P/n for n in ['kam-matched100-20261029','kam-repair-run-20261029','kam-stability-rollout-20261029',N.name,'kam-yz-login-repair-20261030']]
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True) as db:
    limits=dict(db.execute('select name,amount from limits'))
    totals=[{'status':s,'calls':n,'charge_cny':c} for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
    for key,row in rows.items():
        j=jobs[int(key)];root=Path(row.get('release_root',str(N)));d=root/'environments'/j['benchmark']/'runs/suz'/j['task']
        if row['stage']=='running' and live(row):
            state=read(d/'controller.json');events=collections.Counter();transport=collections.Counter();f=d/'agent.jsonl'
            if f.exists():
                for line in f.read_text(errors='replace').splitlines():
                    try:e=json.loads(line)
                    except ValueError:continue
                    events[e.get('event')]+=1
            t=d/'transport-events.jsonl'
            if t.exists():
                for line in t.read_text(errors='replace').splitlines():
                    try:e=json.loads(line)
                    except ValueError:continue
                    if e.get('phase') in ['network_error','response_error','recovery_stopped']:transport[e['phase']]+=1
            active.append({'job':key,'benchmark':j['benchmark'],'task':j['task'],'worker':read(d/'worker-status.json'),
                'step':state.get('step'),'last_agent_activity_age_seconds':round(time.time()-f.stat().st_mtime) if f.exists() else None,
                'protocol_rejected':events['role_protocol_rejected']+events['solver_protocol_rejected'],
                'transport_errors':dict(transport)})
        if row['stage']=='budget_held':
            if any(isinstance(v:=read(r/'environments'/j['benchmark']/'runs/suz'/j['task']/'result.json').get('official_score'),(int,float)) and v>=1 for r in roots):continue
            bucket=j['benchmark']+'/suz/'+j['task'];amounts=dict(db.execute('select status,sum(charge) from calls where bucket=? group by status',(bucket,)))
            cap=limits['bucket:'+bucket]
            held.append({'job':key,'benchmark':j['benchmark'],'task':j['task'],'limit_cny':cap,'charges_by_status':amounts,'remaining_cny':cap-sum(amounts.values())})
v={'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),'active':active,'budget_held':held,
    'total_limit_cny':limits['total'],'accounting':totals}
(N/'history/live-details-latest.json').write_text(json.dumps(v,indent=2));print(json.dumps(v))
