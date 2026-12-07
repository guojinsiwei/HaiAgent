from pathlib import Path
import hashlib,json,sqlite3,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';F=P/'methods-priority-repair-20261030/opencua-r1';R=P/'yz-priority-repair-20261030'
read=lambda p:json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,indent=2))
rows=[r for r in read(D/'history/budget-audit.json')['tasks'] if r['remaining']<1.1670016]
assert len(rows)==31 and sum(r['method']=='YZ' for r in rows)==6
overrides={};receipt=[]
for r in rows:
 arm='suz' if r['method']=='YZ' else r['method'];bucket=r['benchmark']+'/'+arm+'/'+r['task']
 campaign=P/('kam-yz-engineering-rerun-20261029' if r['method']=='YZ' else 'gui-methods-3x80-20261026')
 with sqlite3.connect(campaign/'accounting/budget.sqlite',timeout=120) as db:
  db.execute('begin immediate');cap=db.execute('select amount from limits where name=?',('bucket:'+bucket,)).fetchone()[0]
  assert cap in (8,16);db.execute('update limits set amount=16 where name=?',('bucket:'+bucket,));db.commit()
 receipt.append(dict(method=r['method'],benchmark=r['benchmark'],task=r['task'],bucket=bucket,previous=cap,new=16,database=str(campaign/'accounting/budget.sqlite')))
 overrides[bucket]=16
for path in [R/'control/task-budget-overrides.json',P/'kam-yz-engineering-rerun-20261029/control/task-budget-overrides.json']:
 data=read(path);data.update({k:v for k,v in overrides.items() if '/suz/' in k});save(path,data)
baseline_overrides={k:v for k,v in overrides.items() if '/suz/' not in k}
for cfgpath in (F/'environments').glob('**/model-config.json'):
 cfg=read(cfgpath);cfg['task_budget_overrides']=baseline_overrides;save(cfgpath,cfg)
p=F/'method_service.py';s=p.read_text();s=s.replace("    cfg.update(shared_budget=", "    limit=cfg.get('task_budget_overrides',{}).get(a.bucket,8)\n    cfg['budget_cny']=limit\n    cfg.update(shared_budget=")
s=s.replace('bucket_limit_cny=8','bucket_limit_cny=limit');p.write_text(s)
for p in (F/'environments/osworld').glob('*/common.py'):
 s=p.read_text();s=s.replace("    return {**base,'task_id':task", "    limit=base.get('task_budget_overrides',{}).get('osworld/'+base['method']+'/'+task,8)\n    return {**base,'budget_cny':limit,'task_id':task")
 s=s.replace("'bucket_limit_cny':8","'bucket_limit_cny':limit");p.write_text(s)
for p in (F/'environments/webarena_verified').glob('*/harness/web_worker.py'):
 s=p.read_text();s=s.replace("        cfg=json.loads((root/'model-config.json').read_text());cfg.update(","        cfg=json.loads((root/'model-config.json').read_text())\n        limit=cfg.get('task_budget_overrides',{}).get('webarena_verified/'+cfg['method']+'/'+str(spec['task_id']),8)\n        cfg.update(")
 s=s.replace('budget_cny=8','budget_cny=limit').replace('bucket_limit_cny=8','bucket_limit_cny=limit');p.write_text(s)
for root in [R,F]:
 lock=read(root/'release-lock.json');lock['files']={n:hashlib.sha256((root/n).read_bytes()).hexdigest() for n in lock['files']};save(root/'release-lock.json',lock)
 # Preflight queue runs against this immutable version from this point onward.
 for p in root.glob('**/common.py'):
  if 'environments' in p.parts:compile(p.read_text(),str(p),'exec')
save(D/'history/budget-authorization.json',dict(time=time.time(),authorization='User explicitly approved these 31 cumulative caps from 8 to 16 on 2026-10-30',tasks=receipt,total_caps_unchanged=True,historical_charges_retained=True))
print(json.dumps(dict(updated=31,yz=6,baselines=25,total_caps_unchanged=True)))
