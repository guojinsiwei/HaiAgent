from pathlib import Path
import hashlib,json,py_compile,shutil,socket
R=Path(__file__).resolve().parent
P=Path('/mnt/data3/surf3/t-hld-v05-matched15-20261201')
B=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
assert socket.gethostname()=='l20-G8600-V7' and not (R/'ready.json').exists()
parent=json.loads((P/'ready.json').read_text());all_specs=json.loads((B/'ready.json').read_text())['tasks']
existing={s['task'] for s in parent['tasks']}
chosen=[s for s in all_specs if 'recuris50' in s['base'] and s['task'] not in existing][:15]
assert len(chosen)==15 and len({s['task'] for s in chosen})==15
history=json.loads((R/'hld-original50.json').read_text());pairs=[]
for s in chosen:
 for n,h in s['task_pins'].items():assert hashlib.sha256((Path(s['base'])/'dependencies/official/tasks'/s['task']/n).read_bytes()).hexdigest()==h
 matches=[h for h in history if h['job'].endswith('-hld-'+s['task'])];assert len(matches)==1
 pairs.append(dict(task=s['task'],**matches[0]))
for n,h in parent['deployment_sha256'].items():
 assert hashlib.sha256((P/n).read_bytes()).hexdigest()==h,n
 if n!='coordinator.py':shutil.copy2(P/n,R/n)
for n in ['venv','tools']:(R/n).symlink_to((P/n).resolve(),target_is_directory=True)
for n in ['state','logs']:(R/n).mkdir()
for f in R.glob('*.py'):py_compile.compile(str(f),doraise=True)
ready=dict(parent);ready.update(tasks=chosen,parent=str(P),total_tasks=15,fresh_tasks=15,concurrency=5,global_concurrency=5,campaign_microcny=120000000,
 selection='Next15 in frozen paired50 task order, excluding first15; no selection by new results',scope='Additional15; combined cohort30')
ready['deployment_sha256']={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in parent['deployment_sha256']}
(R/'historical-hld.json').write_text(json.dumps(pairs,indent=2));(R/'ready.json').write_text(json.dumps(ready,indent=2))
print(json.dumps(dict(deployed=True,new_tasks=[s['task'] for s in chosen],combined_tasks=30,global_concurrency=5,max_requests=None,paid_calls=0)))
