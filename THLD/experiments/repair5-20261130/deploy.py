from pathlib import Path
import hashlib,io,json,shutil,socket,tarfile
R=Path(__file__).resolve().parent
OLD=Path('/mnt/data3/surf3/thld-tb2-full89-20261127')
TASKS=['code-from-image','tune-mjcf','portfolio-optimization','count-dataset-tokens','largest-eigenval']
assert socket.gethostname()=='l20-G8600-V7'
assert (OLD/'USER-STOP').exists()
assert not (R/'ready.json').exists()
source=json.loads((R/'source.json').read_text())
assert len(source)==6
for name in ['worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','migrated_proxy.py']:
    shutil.copy2(OLD/name,R/name)
for name in ['venv','tools']:(R/name).symlink_to(OLD/name,target_is_directory=True)
replacements={'thld/src/'+n:s.encode() for n,s in source.items()}
seen=set()
with tarfile.open(OLD/'runtime.tar.gz') as old,tarfile.open(R/'runtime.tar.gz','w:gz') as new:
    for member in old:
        if member.name in replacements:
            data=replacements[member.name];member.size=len(data);new.addfile(member,io.BytesIO(data));seen.add(member.name)
        else:new.addfile(member,old.extractfile(member) if member.isfile() else None)
assert seen==set(replacements)
ready=json.loads((OLD/'ready.json').read_text());ready['tasks']=[s for s in ready['tasks'] if s['task'] in TASKS]
assert len(ready['tasks'])==5
for spec in ready['tasks']:
    for name,digest in spec['task_pins'].items():assert hashlib.sha256((Path(spec['base'])/'dependencies/official/tasks'/spec['task']/name).read_bytes()).hexdigest()==digest
ready.update(total_tasks=5,fresh_tasks=5,campaign_microcny=40000000,concurrency=2,scope='five regression tasks only',parent_campaign_stays_stopped=True,source_sha256={n:hashlib.sha256(s.encode()).hexdigest() for n,s in source.items()})
for name in ['state','logs']:(R/name).mkdir()
ready['deployment_sha256']={n:hashlib.sha256((R/n).read_bytes()).hexdigest() for n in ['runtime.tar.gz','worker.py','agents.py','entry_harbor.py','environment_start.py','storage_guard.py','coordinator.py']}
(R/'ready.json').write_text(json.dumps(ready,indent=2))
print(json.dumps({'deployed':True,'tasks':TASKS,'concurrency':2,'source_sha256':ready['source_sha256']}))
