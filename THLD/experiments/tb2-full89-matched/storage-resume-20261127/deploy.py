from pathlib import Path
import hashlib,json,os,shutil,subprocess
from storage_guard import capacity,healthy,save
R=Path(__file__).resolve().parent
P=Path('/mnt/sdb/home/lizh639/thld-tb2-full89-matched-20261126');PREV=P/'environment-recovery-20261126'
assert not (R/'ready.json').exists()
assert capacity(R)['device']!=capacity(P)['device'] and healthy(capacity(R))
previous=json.loads((PREV/'VERIFIED.json').read_text())
for name,digest in previous['deployment_sha256'].items():assert hashlib.sha256((PREV/name).read_bytes()).hexdigest()==digest,name
# No in-flight method requests or original coordinators may be silently replayed.
entries={str(root/name).encode() for root in [P,PREV] for name in ['worker.py','coordinator.py','resume.py']}
for p in Path('/proc').iterdir():
    if not p.name.isdigit():continue
    try:args=(p/'cmdline').read_bytes().split(b'\0')
    except (FileNotFoundError,PermissionError):continue
    assert not entries.intersection(args),f'Original process still alive: {p.name}'
profile=json.loads((P/'ready.json').read_text());preserved=[];pending=[]
for spec in profile['tasks']:
    task=spec['task'];state=None;source=None
    for root in [PREV,P]:
        path=root/'state'/f'{task}.json'
        if path.exists():state=json.loads(path.read_text());source=root;break
    if state:
        assert state['phase']=='finished'
        preserved.append(dict(state,source=str(source)))
    else:
        for root in [P,PREV]:
            assert not (root/'state'/f'{task}.started').exists()
            assert not (root/'jobs'/('thld-'+task)).exists()
            assert not (root/'preflight-02'/('preflight-02-'+task)).exists()
        pending.append(task)
assert len(preserved)==9 and len(pending)==80
save(R/'resume-plan.json',dict(preserved=preserved,pending=pending))
for name in ['agents.py','entry_harbor.py','environment_start.py','runtime.tar.gz','entry.mjs','worker.py','report.py']:shutil.copy2(PREV/name,R/name)
infrastructure=['lifecycle_guard.py','verifier_setup.py','submission_snapshot.py','storage.py','image_readiness.py']
pins={};base_map={}
for batch in profile['batches']:
    old=Path(batch['base']);new=R/'benchmark'/old.name;new.mkdir(parents=True)
    base_map[str(old)]=str(new)
    for name in infrastructure+['tasks.json','protocol.json','budget-profile.json']:
        shutil.copy2(old/name,new/name);pins[str((new/name).relative_to(R))]=hashlib.sha256((new/name).read_bytes()).hexdigest()
    (new/'dependencies').mkdir()
    shutil.copy2(old/'dependencies/network_proxy.py',new/'dependencies/network_proxy.py')
    shutil.copytree(old/'dependencies/official/tasks',new/'dependencies/official/tasks')
    # Attested archives are read-only inputs; verifier_setup never writes this cache.
    (new/'dependency-cache').symlink_to(old/'dependency-cache',target_is_directory=True)
    (new/'image-cache').mkdir()
    for task in [s['task'] for s in profile['tasks'] if s['base']==str(old)]:
        src=old/'image-cache'/task;dst=new/'image-cache'/task;dst.mkdir()
        for name in ['source.json','ready.json']:
            if (src/name).exists():shutil.copy2(src/name,dst/name)
    batch['historical_base']=str(old);batch['base']=str(new)
for spec in profile['tasks']:
    spec['historical_base']=spec['base'];spec['base']=base_map[spec['base']]
    taskdir=Path(spec['base'])/'dependencies/official/tasks'/spec['task']
    for name,digest in spec['task_pins'].items():assert hashlib.sha256((taskdir/name).read_bytes()).hexdigest()==digest
for name in ['state','logs','launches','tmp','cache','host-state']:(R/name).mkdir(exist_ok=True)
save(R/'ready.json',profile)
save(R/'MIGRATION.json',dict(original=str(P),previous=str(PREV),new=str(R),storage=capacity(R),preserved_tasks=9,pending_tasks=80,configuration_unchanged=True,runtime_sha256=hashlib.sha256((R/'runtime.tar.gz').read_bytes()).hexdigest(),infrastructure_sha256=pins,read_only_dependencies=True))
print(json.dumps(dict(deployed=True,new_root=str(R),pending=80,preserved=9,storage=capacity(R))))
