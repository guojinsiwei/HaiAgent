"""Apply the user's explicit two-bucket limit change; preserve all charges."""
from pathlib import Path
import json,sys,time
N=Path('/data/share/lizh639/kam-yz-engineering-rerun-20261029');S=N/'SUZ'
overrides={'osworld/suz/a5bbbcd5-b398-4c91-83d4-55e1e31bbb81':16,'webarena_verified/suz/782':16}
p=N/'environments/osworld/common.py';source=p.read_text()
old="    base=json.loads((ROOT/'model-config.json').read_text())\n"
new=old+"    overrides=CAMPAIGN/'control/task-budget-overrides.json'\n    limit=json.loads(overrides.read_text()).get('osworld/suz/'+task,8) if overrides.exists() else 8\n    if not isinstance(limit,(int,float)) or isinstance(limit,bool) or not 0<limit<=800:raise ValueError('Invalid authorized task budget')\n"
assert source.count(old)==1 and "'budget_cny':8" in source
source=source.replace(old,new).replace("'budget_cny':8","'budget_cny':limit").replace("'bucket_limit_cny':8","'bucket_limit_cny':limit")
compile(source,str(p),'exec');p.write_text(source)
for p in [S/'integrations/webarena_verified/web_worker.py',N/'environments/webarena_verified/harness/web_worker.py']:
    source=p.read_text();needle="        cfg=json.loads((root/'model-config.json').read_text());cfg.update(mode='suz',task_id='webarena-'+str(spec['task_id']),budget_cny=8,"
    assert source.count(needle)==1
    prefix="        overrides=Path('/control/task-budget-overrides.json')\n        limit=json.loads(overrides.read_text()).get('webarena_verified/suz/'+str(spec['task_id']),8) if overrides.exists() else 8\n        if not isinstance(limit,(int,float)) or isinstance(limit,bool) or not 0<limit<=800:raise ValueError('Invalid authorized task budget')\n"
    source=source.replace(needle,prefix+needle.replace('budget_cny=8','budget_cny=limit')).replace('total_limit_cny=800,bucket_limit_cny=8','total_limit_cny=800,bucket_limit_cny=limit')
    compile(source,str(p),'exec');p.write_text(source)
sys.path.insert(0,str(S));from python.shared_budget import SharedBudget
budget=SharedBudget({'path':str(N/'accounting/budget.sqlite'),'bucket':next(iter(overrides)),'total_limit_cny':800,'bucket_limit_cny':8})
with budget.connect() as db:
    assert db.execute("select amount from limits where name='total'").fetchone()[0]==800
    before={k:db.execute('select amount from limits where name=?',('bucket:'+k,)).fetchone()[0] for k in overrides}
    assert set(before.values())=={8}
    charges=db.execute('select count(*),sum(charge) from calls').fetchone()
    for bucket,cap in overrides.items():db.execute('update limits set amount=? where name=?',(cap,'bucket:'+bucket))
    assert db.execute('select count(*),sum(charge) from calls').fetchone()==charges
budget.close()
(N/'control/task-budget-overrides.json').write_text(json.dumps(overrides,indent=2))
receipt={'time':time.time(),'explicit_user_authorization':True,'before':before,'after':overrides,'total_limit_cny':800,'charges_and_reservations_retained':True}
(N/'history/budget-change.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
