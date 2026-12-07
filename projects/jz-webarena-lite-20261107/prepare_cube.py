"""Freeze a three-site Lite cohort before any model call or browser action."""
from pathlib import Path
import hashlib
import json
import sys
import tarfile

base=Path('/mnt/lizh639/jz-webarena-lite-20261107');root=base/'solver-seed'
runtime=root/'jz-runtime';runtime.mkdir(exist_ok=True)
with tarfile.open(root/'runtime.tar.gz') as archive:archive.extractall(runtime,filter='data')
sys.path.insert(0,str(runtime))
from additive.prepare import prepare,verify_prepared

official=base/'official/VisualAgentBench/VAB-WebArena-Lite/new/test_webarena_lite.raw.json'
rows=json.loads(official.read_text())
counts={'shopping':[22,4,3,15],'shopping_admin':[17,3,3,11],'reddit':[9,1,2,6]}
tasks=[]
for site,split_counts in counts.items():
    pool=[r for r in rows if r['sites']==[site]]
    pool.sort(key=lambda r:hashlib.sha256(('jz-solver-lite-v1:'+str(r['task_id'])).encode()).hexdigest())
    offset=0
    for split,count in zip(['train','development','validation','heldout'],split_counts):
        for row in pool[offset:offset+count]:
            tasks.append(dict(task_id='webarena-lite-'+str(row['task_id']),split=split,domain=site,
                              instruction=row['intent'],environment_task={'official_task':row}))
        offset+=count
tasks.sort(key=lambda t:({'train':0,'development':1,'validation':2,'heldout':3}[t['split']],
                        hashlib.sha256(('order:'+t['task_id']).encode()).hexdigest()))
if not (root/'prepared').exists():
    prepare(root/'prepared','glm-5.3-flash',tasks=tasks,design='solver_seed_v1',
            limits=dict(max_steps=30,max_requests=180,max_seconds=1800))
plan=verify_prepared(root/'prepared')
settings=dict(benchmark='webarena_lite',per_arm_concurrency=2,provision_seconds=2100,
              pythonpath=[str(root),str(runtime),str(runtime/'yz_source'),str(base/'extra-deps'),str(base/'runtime-official')])
(root/'settings.json').write_text(json.dumps(settings,indent=2))
(root/'cohort.json').write_text(json.dumps(dict(total=len(tasks),splits={s:sum(t['split']==s for t in tasks)
    for s in ['train','development','validation','heldout']},sites=list(counts),source_sha256=plan['source_sha256'],
    official_tasks_sha256=hashlib.sha256(official.read_bytes()).hexdigest(),
    note='Three-site subset; official VAB browser/scorer with Verified-derived backend images and metered GLM fuzzy judge; report separately from canonical leaderboard.'),indent=2))
print(json.dumps(dict(root=str(root),source_sha256=plan['source_sha256'],tasks=len(tasks))))
