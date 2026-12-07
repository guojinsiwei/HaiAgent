from pathlib import Path
import collections,json,math,sqlite3,time
N=Path('/data/share/lizh639/kam-matched100-20261029');P=N.parent
def read(p,default=None):
    try:return json.loads(p.read_text())
    except (ValueError,OSError):return default or {}
out={'time':time.time(),'root':str(N),'groups':{},'transport':{},'gates':{},'faults':[]}
for b in ['osworld','webarena_verified']:
    cfg=read(N/'environments'/b/'model-config.json')
    out['transport'][b]={k:cfg.get(k) for k in ['completion_transport','stream_responses','request_timeout','max_requests','max_steps','max_seconds','critic_backend','solver_model','role_model','provider_hold_file']}
    out['gates'][b]=read(N/'gates'/(b+'.json'))
    roots=list((N/'environments'/b/'runs/suz').glob('*'))
    counts=collections.Counter();scores=[];roles=collections.Counter()
    for d in roots:
        result=read(d/'result.json');worker=read(d/'worker-status.json');dep=read(d/'deployment.json')
        counts[worker.get('stage',dep.get('stage','setup'))]+=1
        score=result.get('official_score')
        if isinstance(score,(float,int)) and math.isfinite(score):scores.append(score)
        error=result.get('error') or result.get('grading_error') or worker.get('error') or dep.get('error')
        if error:out['faults'].append({'benchmark':b,'task':d.name,'error':str(error)[:600]})
        events=d/'agent.jsonl'
        if events.exists():
            for line in events.read_text().splitlines():
                try:e=json.loads(line)
                except ValueError:continue
                if e.get('event')=='role_output':roles[e.get('role')]+=1
    out['groups'][b]={'directories':len(roots),'worker_stages':dict(counts),'scores':len(scores),'passed':sum(s>=1 for s in scores),'role_outputs':dict(roles)}
out['queue']=read(N/'status.json')
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True) as db:
    cols=[r[1] for r in db.execute('pragma table_info(calls)')]
    out['accounting']={'columns':cols,'calls':db.execute('select count(*) from calls').fetchone()[0],'accounted_cny':db.execute('select coalesce(sum(charge),0) from calls').fetchone()[0],'limits':dict(db.execute('select name,amount from limits'))}
    if 'status' in cols:out['accounting']['statuses']=dict(db.execute('select status,count(*) from calls group by status'))
proc=read(N/'dispatch-process.json');out['dispatch_alive']=False
if proc:
    try:
        st=Path('/proc',str(proc['pid']),'stat').read_text().rsplit(')',1)[1].split()
        out['dispatch_alive']=st[0] not in ['Z','X'] and int(st[19])==proc['start_ticks']
    except OSError:pass
state=read(N/'queue-state.json');live=0
for row in state.get('rows',{}).values():
    if row.get('stage')!='running':continue
    try:
        st=Path('/proc',str(row['pid']),'stat').read_text().rsplit(')',1)[1].split()
        live+=st[0] not in ['Z','X'] and int(st[19])==row['start_ticks']
    except OSError:pass
out['actual_live_jobs']=live
(N/'launch-observation.json').write_text(json.dumps(out,indent=2))
out['accounting']['limits']={'total':out['accounting']['limits'].get('total'),'bucket_count':len(out['accounting']['limits'])-1,'bucket_caps':sorted(set(v for k,v in out['accounting']['limits'].items() if k!='total'))}
print(json.dumps(out))
