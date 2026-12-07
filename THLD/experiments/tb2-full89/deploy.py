from pathlib import Path
import hashlib,json,shutil
R=Path(__file__).resolve().parent
HOME=Path('/mnt/sdb/home/lizh639')
PREV=HOME/'thld-tb2-regression6b-20261126'
assert not (R/'ready.json').exists()
prior=json.loads((PREV/'ready.json').read_text())
assert hashlib.sha256((PREV/'runtime.tar.gz').read_bytes()).hexdigest()==prior['runtime_sha256']
for n in ['agents.py','entry.mjs','runtime.tar.gz']:shutil.copy2(PREV/n,R/n)
entry=(PREV/'entry_harbor.py').read_text().replace("OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')","import os\nOLD=Path(os.environ['THLD_BENCH_ROOT'])")
assert "OLD=Path(os.environ['THLD_BENCH_ROOT'])" in entry
(R/'entry_harbor.py').write_text(entry)
s=(PREV/'campaign.py').read_text();s=s[:s.index('def evaluate(task):')]
s=s.replace("OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')","OLD=Path(os.environ['THLD_BENCH_ROOT'])")
assert "OLD=Path(os.environ['THLD_BENCH_ROOT'])" in s
(R/'worker.py').write_text(s+'\n'+(R/'worker_tail.py').read_text())
tasks=[];seen=set()
for name in ['tb2-hld-recuris50-20261020','tb2-hld-recuris39-20261021']:
    base=HOME/name
    assert json.loads((base/'protocol.json').read_text())['commit']=='69671fbaac6d67a7ef0dfec016cc38a64ef7a77c'
    for row in json.loads((base/'tasks.json').read_text())['tasks']:
        task=row['name'];assert task not in seen;seen.add(task)
        directory=base/'dependencies/official/tasks'/task
        pins={str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [directory/'task.toml',directory/'instruction.md',directory/'tests/test.sh']}
        images=list((base/'jobs').glob('*hld*'+task+'/*/agent/image-check.json'))
        assert images, task
        assert (base/'dependency-cache'/task/'ready.json').exists()
        tasks.append(dict(task=task,base=str(base),task_pins=pins,image_check=str(images[0])))
assert len(tasks)==89 and set(prior['tasks'])<=seen
for name in ['state','logs']:(R/name).mkdir(exist_ok=True)
protocol=dict(prior,tasks=tasks,reuse_tasks=prior['tasks'],new_tasks=83,total_tasks=89,benchmark_commit='69671fbaac6d67a7ef0dfec016cc38a64ef7a77c',cross_task_memory=False)
protocol.pop('historical_successes',None)
(R/'ready.json').write_text(json.dumps(protocol,indent=2))
print(json.dumps(dict(ready=True,total=89,reused=6,new=83,concurrency=2,paid_calls=0)))
