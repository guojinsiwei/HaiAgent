"""Compact, read-only R2 progress with actual shared cost and candidate state."""
from pathlib import Path
import json,os,sqlite3,time
R=Path(__file__).resolve().parent
def read(name,default=None):
    path=R/name
    return json.loads(path.read_bytes()) if path.exists() else default
launch=read('launch-continuation-r2.json') or read('launch-r2.json',{});alive=False
if launch:
    try:os.kill(launch['pid'],0);alive=True
    except ProcessLookupError:pass
original=read('live-status-r2.json',{});continuation=read('continuation-r2/status.json')
state=continuation or original;learning=read('batch-learning-r2/status.json',{})
registry=read('registry-r2/experience-store.json',{});plan=read('evaluation-plan-r2.json')
with sqlite3.connect('file:'+str(R/'budget.sqlite')+'?mode=ro',uri=True) as db:
    costs=[{'status':s,'calls':n,'cny':c} for s,n,c in db.execute('select status,count(*),sum(charge) from calls group by status')]
proposals=[]
for file in sorted((R/'batch-learning-r2').glob('proposal-*.json')):
    value=json.loads(file.read_bytes());proposals.append({'file':file.name,
        'experience_kinds':[row.get('kind') for row in value.get('experiences',[])],
        'workflow_present':'workflow' in value,'reason':value.get('reason'),
        'error':read('batch-learning-r2/'+file.name.replace('proposal-','error-'))})
value={'checked_at':time.time(),'alive':alive,'pid':launch.get('pid'),'status':state.get('status'),
    'error':state.get('error'),'learning_status':learning.get('status'),
    'learning_error':learning.get('error'),'candidate_id':learning.get('candidate',{}).get('id'),
    'registry':{'sources':len(registry.get('sources',{})),'proposals':len(registry.get('proposals',{})),
        'versions':len(registry.get('versions',{})),'active':registry.get('active'),
        'promotions':sum(r.get('action')=='promote' for r in registry.get('history',[]))},
    'changes':plan,'evaluation':read('continuation-r2/evaluation-result.json') or read('evaluation-result-r2.json'),
    'coverage':read('continuation-r2/coverage-diagnostics.json') or read('coverage-diagnostics-r2.json'),
    'inheritance':read('continuation-r2/inheritance.json') or read('inheritance-r2.json'),'accounting':costs,
    'remaining_cny':10-sum(r['cny'] for r in costs),'proposals':proposals,
    'results':[{key:r.get(key) for key in ('label','task_id','official_score','model_requests','outcome_kind')}
        for r in [*original.get('results',[]),*(continuation or {}).get('new_results',[])]]}
print(json.dumps(value,ensure_ascii=False,indent=2))
