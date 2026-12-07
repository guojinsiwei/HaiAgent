"""Build once into independent roots, with existing CPU runtimes and read-only key."""
import hashlib,json,os,shutil,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;B=R.parent/'opencua-baseline-516-20261026'
assert not (R/'release-lock.json').exists(),'Existing deployment preserved'
for name in ['accounting','logs','gates','preflights','archives']:(R/name).mkdir(exist_ok=True)
(R/'secrets').symlink_to('/data/share/lizh639/suz-osworld30-20261024/secrets',target_is_directory=True)
shutil.copy2(B/'record_archive.py',R/'record_archive.py')
for builder in ['build_osworld.py','build_web.py','build_android.py']:
    subprocess.run([sys.executable,str(R/builder)],check=True,cwd=R)
files={}
for p in R.glob('*'):
    if p.is_file() and (p.suffix=='.py' or p.name in ['source-lock.json','selection-lock.json','experiment.json','model-config.json','jobs.json']):
        files[p.relative_to(R).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
for b in ['osworld','webarena_verified','androidworld']:
    root=R/'environments'/b
    for folder in [root,root/'harness',root/'tasks']:
        if not folder.exists():continue
        for p in folder.rglob('*') if folder!=root else folder.iterdir():
            if p.is_file() and p.suffix in ['.py','.json'] and '__pycache__' not in p.parts and not p.name.startswith(('ready-','runtime-ready','grader-ready')):
                files[p.relative_to(R).as_posix()]=hashlib.sha256(p.read_bytes()).hexdigest()
(R/'release-lock.json').write_text(json.dumps(dict(created=time.time(),files=files),indent=2))
from release_gate import verify
print(json.dumps(verify()))
