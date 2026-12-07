from pathlib import Path
import hashlib,json,shutil,time
N=Path('/data/share/lizh639/kam-repair-run-20261029');OLD=N.parent/'kam-matched100-20261029'
assert not (N/'dispatch-process.json').exists()
plan=json.loads((N/'repair-plan.json').read_text())
p=N/'experiment.json';assert not p.exists()
p.write_text(json.dumps({'authorized':True,'method':'KaM engineering repair','created':time.time(),
    'original_campaign':str(OLD),'budget_mode':'shared_original_not_new',
    'total_budget_cny':800,'per_task_cny':8,'all_roles_and_prior_attempts_included':True,
    'selected_jobs':[r['job'] for r in plan['selected']],'cpu_only':True,'cross_task_memory':False},indent=2))
if (OLD/'task-holds.json').exists():shutil.copy2(OLD/'task-holds.json',N/'task-holds.json')
print(json.dumps({'authorization_metadata_ready':True,'shared_accounting':str((N/'accounting').resolve())}))
