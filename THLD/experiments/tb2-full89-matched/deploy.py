from pathlib import Path
import hashlib,json,shutil,tarfile,io
R=Path(__file__).resolve().parent
HOME=Path('/mnt/sdb/home/lizh639')
PREV=HOME/'thld-tb2-regression6b-20261126'
assert not (R/'ready.json').exists() and not (R/'launch.json').exists()
prior=json.loads((PREV/'ready.json').read_text())
assert hashlib.sha256((PREV/'runtime.tar.gz').read_bytes()).hexdigest()==prior['runtime_sha256']
source=json.loads((R/'source.json').read_text())
assert len(source)==6 and 'maxCostMicroCny' in source['dsh.mjs']
shutil.copy2(PREV/'agents.py',R/'agents.py')
entry=(PREV/'entry_harbor.py').read_text().replace("OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')","import os\nOLD=Path(os.environ['THLD_BENCH_ROOT'])")
assert "OLD=Path(os.environ['THLD_BENCH_ROOT'])" in entry
(R/'entry_harbor.py').write_text(entry)
s=(PREV/'campaign.py').read_text();s=s[:s.index('def evaluate(task):')]
s=s.replace("OLD=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')","OLD=Path(os.environ['THLD_BENCH_ROOT'])")
# Each process writes its own state; avoid a shared live-status file.
s='\n'.join(line for line in s.splitlines() if "'status.json' if offline" not in line)
(R/'worker.py').write_text(s+'\n'+(R/'worker_tail.py').read_text())
replacements={f'thld/src/{k}':v for k,v in source.items()}
replacements['thld-entry.mjs']=(R/'entry.mjs').read_text()
seen=set()
with tarfile.open(PREV/'runtime.tar.gz','r:gz') as old,tarfile.open(R/'runtime.tar.gz','w:gz') as new:
    for member in old:
        if member.name in replacements:
            data=replacements[member.name].encode();member.size=len(data);new.addfile(member,io.BytesIO(data));seen.add(member.name)
        else:new.addfile(member,old.extractfile(member) if member.isfile() else None)
assert seen==set(replacements)
tasks=[];seen=set();batches=[]
for name,count,concurrency in [('tb2-hld-recuris50-20261020',50,2),('tb2-hld-recuris39-20261021',39,4)]:
    base=HOME/name;protocol=json.loads((base/'protocol.json').read_text());budget=json.loads((base/'budget-profile.json').read_text())
    assert protocol['commit']=='69671fbaac6d67a7ef0dfec016cc38a64ef7a77c'
    assert protocol['temperature']==0 and protocol['thinking'] is False and protocol['concurrency']['per_arm']==concurrency
    for k,v in dict(task_limit_microcny=8000000,input_ceiling_tokens=128000,max_output_tokens=16384,requests_per_task=400,tools_per_task=600,solver_seconds=7200).items():assert budget[k]==v,(k,budget[k])
    batches.append(dict(base=str(base),task_count=count,concurrency=concurrency,protocol_sha256=hashlib.sha256((base/'protocol.json').read_bytes()).hexdigest(),budget_sha256=hashlib.sha256((base/'budget-profile.json').read_bytes()).hexdigest()))
    for task in protocol['selection']:
        assert task not in seen;seen.add(task)
        directory=base/'dependencies/official/tasks'/task
        pins={str(p.relative_to(directory)):hashlib.sha256(p.read_bytes()).hexdigest() for p in directory.rglob('*') if p.is_file()}
        images=list((base/'jobs').glob('*hld*'+task+'/*/agent/image-check.json'))
        if not images:images=list((HOME/'tb2-hld-recuris39-repair4-20261021/jobs').glob('*hld*'+task+'*/*/agent/image-check.json'))
        assert images,task
        assert (base/'dependency-cache'/task/'ready.json').exists()
        tasks.append(dict(task=task,base=str(base),task_pins=pins,image_check=str(images[0])))
assert len(tasks)==89
for name in ['state','logs']:(R/name).mkdir(exist_ok=True)
files=['runtime.tar.gz','agents.py','entry_harbor.py','entry.mjs','worker.py','coordinator.py']
protocol=dict(tasks=tasks,batches=batches,total_tasks=89,fresh_tasks=89,reused_results=0,
    model='deepseek-flash',endpoint='https://api.taotoken.net/token/v1/messages',temperature=0,thinking=False,
    max_requests=400,max_tools=600,context_window=128000,max_output_tokens=16384,max_cumulative_tokens=None,
    task_microcny=8000000,campaign_microcny=712000000,request_timeout_ms=180000,solver_seconds=7200,
    benchmark_commit='69671fbaac6d67a7ef0dfec016cc38a64ef7a77c',cross_task_memory=False,automatic_paid_retries=False,
    cost_basis='Historical peak-rate estimate: input/cache-write 2, cache-read 0.04, output 8 CNY/M. Not actual Credits invoice.',
    source_sha256={k:hashlib.sha256(v.encode()).hexdigest() for k,v in source.items()},
    deployment_sha256={k:hashlib.sha256((R/k).read_bytes()).hexdigest() for k in files})
(R/'ready.json').write_text(json.dumps(protocol,indent=2))
obsolete=HOME/'thld-tb2-full89-20261126'
assert not (obsolete/'launch.json').exists()
(obsolete/'SUPERSEDED.json').write_text(json.dumps(dict(replacement=str(R),reason='Match historical HLD configuration; 89 fresh tasks, no reused high-token scores')))
print(json.dumps(dict(ready=True,total=89,fresh=89,concurrency_by_batch=[2,4],paid_calls=0)))
