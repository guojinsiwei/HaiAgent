"""Read-only inventory of actual bare baseline trials and current cohort overlap."""
from pathlib import Path
import collections,datetime,json,os,sqlite3
P=Path('/data/share/lizh639');B=P/'opencua-baseline-516-20261026';N=P/'kam-yz-engineering-rerun-20261029'
def read(path):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return {}
def records(path):
    if not path.exists():return []
    out=[]
    for line in path.read_text().splitlines():
        try:out.append(json.loads(line))
        except ValueError:pass
    return out
jobs=read(N/'jobs.json');targets={(j['benchmark'],str(j['task'])) for j in jobs}
groups={};rows=[]
for benchmark,prefix in [('osworld','osworld'),('webarena_verified','webarena_verified')]:
    roots=sorted([p for p in B.glob(prefix+'*') if p.is_dir()],key=lambda p:(p.stat().st_mtime,p.name))
    roots=sorted(roots,key=lambda p:(p.name!=prefix,p.stat().st_mtime,p.name))
    latest={};all_trials=[]
    for root in roots:
        for out in sorted((root/'runs/opencua_baseline').glob('*')):
            if not out.is_dir():continue
            result=read(out/'result.json');status=read(out/'worker-status.json');deployment=read(out/'deployment.json')
            cfg=read(out/'run-config.json');ledger=records(out/'cost-ledger.jsonl')
            settled=[e for e in ledger if e.get('status')=='settled']
            score=result.get('official_score');error=result.get('error') or result.get('grading_error') or status.get('error') or deployment.get('error')
            entered=bool(settled) or result.get('model_requests',0)>0
            normal=isinstance(score,(int,float)) and not error and 'budget' not in str(result.get('agent_status','')).lower()
            agent=records(out/'agent.jsonl')
            item=dict(benchmark=benchmark,task=out.name,root=root.name,directory=str(out),
                official_score=score,normal_scored=normal,passed=normal and score>=1,engineering_error=error,
                stage=status.get('stage') or deployment.get('stage',deployment.get('status')),
                model_requests=result.get('model_requests'),settled_ledger_rows=len(settled),entered_model=entered,
                bare_mode=cfg.get('mode'),solver_model=cfg.get('solver_model',cfg.get('model')),
                suz_role_outputs=sum(e.get('event')=='role_output' for e in agent),
                matches_current_yz=(benchmark,out.name) in targets)
            all_trials.append(item)
            previous=latest.get(out.name)
            # An unstarted/empty retry does not erase an existing real execution.
            if previous is None or entered or normal or not previous['entered_model']:latest[out.name]=item
    summary=dict(attempt_directories=len(all_trials),unique_tasks=len(latest),
        entered_model=sum(r['entered_model'] for r in latest.values()),
        normal_scored=sum(r['normal_scored'] for r in latest.values()),passed=sum(r['passed'] for r in latest.values()),
        with_engineering_error=sum(bool(r['engineering_error']) for r in latest.values()),
        current_yz_matched=sum(r['matches_current_yz'] for r in latest.values()),
        current_yz_entered=sum(r['matches_current_yz'] and r['entered_model'] for r in latest.values()),
        current_yz_normal_scored=sum(r['matches_current_yz'] and r['normal_scored'] for r in latest.values()),
        current_yz_passed=sum(r['matches_current_yz'] and r['passed'] for r in latest.values()),
        roots=[r.name for r in roots],
        model_modes=dict(collections.Counter((str(r['bare_mode']),str(r['solver_model'])) for r in latest.values()).most_common()) if False else
            [{'mode':k[0],'model':k[1],'tasks':v} for k,v in collections.Counter((str(r['bare_mode']),str(r['solver_model'])) for r in latest.values()).most_common()])
    summary['success_rate_percent']=round(100*summary['passed']/summary['normal_scored'],2) if summary['normal_scored'] else None
    summary['current_yz_success_rate_percent']=round(100*summary['current_yz_passed']/summary['current_yz_normal_scored'],2) if summary['current_yz_normal_scored'] else None
    groups[benchmark]=summary;rows.extend(all_trials)
    groups[benchmark]['matched_tasks']=[r for r in latest.values() if r['matches_current_yz']]
    groups[benchmark]['missing_current_yz_tasks']=[t for b,t in targets if b==benchmark and t not in latest]
processes=[]
for entry in Path('/proc').iterdir():
    if not entry.name.isdigit():continue
    try:
        args=(entry/'cmdline').read_bytes().split(b'\0')
        relevant=[a.decode(errors='replace') for a in args[1:] if a.startswith(str(B).encode()+b'/') and b'/.venv/' not in a]
        if relevant:processes.append(dict(pid=int(entry.name),arguments=relevant))
    except (OSError,ValueError):pass
data=dict(checked_at=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).isoformat(),
    baseline_root=str(B),groups=groups,baseline_processes=processes,all_attempts=rows)
destination=N/'history/bare-baseline-inventory.json';destination.write_text(json.dumps(data,indent=2))
print(json.dumps({**{k:v for k,v in data.items() if k!='all_attempts'},
    'groups':{k:{key:value for key,value in group.items() if key not in ['matched_tasks','missing_current_yz_tasks']} for k,group in groups.items()},
    'full_receipt':str(destination)},ensure_ascii=False))
