"""Read-only rollout, version and budget snapshot."""
from pathlib import Path
import collections,datetime,json,math,sqlite3,time
N=Path('/data/share/lizh639/kam-stability-rollout-20261029')
def read(p):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return {}
def alive(r):
    try:
        s=Path('/proc',str(r['pid']),'stat').read_text().rsplit(')',1)[1].split()
        return s[0] not in ('Z','X') and (r.get('start_ticks') is None or int(s[19])==r['start_ticks'])
    except (OSError,KeyError,ValueError):return False
out={'display_name':read(N/'run-display-name.json').get('display_name','YZ'),
     'checked_at':datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
     'status':read(N/'status.json'),'dispatch_alive':alive(read(N/'dispatch-process.json')),
     'preflights':{},'results':{},'running_config_examples':{}}
for b in ['osworld','webarena_verified']:
    gate=read(N/'gates'/(b+'.json'));p=read(N/'preflight-processes.json').get(b,{})
    out['preflights'][b]={'passed':gate.get('passed',False),'process_alive':alive(p)}
    if not gate.get('passed'):
        log=N/'preflight-logs'/(b+'.log')
        if log.exists():out['preflights'][b]['tail']=log.read_text(errors='replace')[-1800:]
    scores=[];statuses=collections.Counter();steps=0;calls=0
    for d in (N/'environments'/b/'runs/suz').glob('*'):
        r=read(d/'result.json');score=r.get('official_score')
        if isinstance(score,(int,float)) and math.isfinite(score):scores.append(score)
        if r:statuses[str(r.get('agent_status'))]+=1
        ledger=d/'cost-ledger.jsonl'
        if ledger.exists():calls+=len({json.loads(line)['id'] for line in ledger.read_text().splitlines()})
        cfg=read(d/'run-config.json')
        if cfg and b not in out['running_config_examples']:
            out['running_config_examples'][b]={k:cfg.get(k) for k in ['request_timeout','max_billable_output_tokens','transport_gate_directory','controller_gate_directory','hld_controls','route_execution','structured_context']}
        state=read(d/'controller.json');steps+=state.get('step',0)
    out['results'][b]={'scored':len(scores),'passed':sum(x>=1 for x in scores),'model_requests':calls,'controller_steps':steps,'stop_statuses':dict(statuses)}
plan=read(N/'rollout-plan.json');out['planned_new_attempts']=len(plan.get('selected',[]));out['preserved_old_results']=len(plan.get('preserved',[]))
with sqlite3.connect('file:'+str(N/'accounting/budget.sqlite')+'?mode=ro',uri=True,timeout=120) as db:
    out['billing_by_status']=list(db.execute('select status,count(*),sum(charge) from calls group by status'))
out['admission']={p:read(N/'control/admission'/p/'settings.json') for p in ['model','controller']}
print(json.dumps(out,ensure_ascii=False))
