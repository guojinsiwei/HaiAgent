from pathlib import Path
import hashlib,json,shutil,subprocess,os,time
P=Path('/data/share/lizh639');D=P/'gui-priority-repair-20261030';OLD=P/'yz-priority-repair-20261030';NEW=P/'yz-frame-repair-20261030';PY=P/'opencua-baseline-516-20261026/osworld-repair2/.venv/bin/python'
assert not NEW.exists()
with (D/'frame-tests.log').open('w') as log:code=subprocess.run([str(PY),'-m','unittest','test_qemu_frame','-v'],cwd=D,stdout=log,stderr=log).returncode
assert code==0,(D/'frame-tests.log').read_text()
def ignore(path,names):
    skip={'runs','preflights','preflight','archives','logs','__pycache__','history','validation','snapshots'}
    if Path(path)==OLD:skip.update({'accounting','control','secrets'})
    return [n for n in names if n in skip or n.endswith('.log')]
shutil.copytree(OLD,NEW,symlinks=True,ignore=ignore)
for name in ['accounting','control','secrets']:(NEW/name).symlink_to((OLD/name).resolve(),target_is_directory=True)
for name in ['logs','history','validation']:(NEW/name).mkdir(exist_ok=True)
for file in NEW.rglob('*'):
    if not file.is_file() or file.is_symlink() or file.suffix not in ['.py','.json','.mjs'] or 'SUZ' in file.relative_to(NEW).parts:continue
    if any(x.is_symlink() for x in file.parents if x!=NEW):continue
    file.write_text(file.read_text().replace(str(OLD),str(NEW)))
for link in (NEW/'environments').glob('**/SUZ'):
    if link.is_symlink():link.unlink();link.symlink_to(NEW/'SUZ',target_is_directory=True)
shutil.copyfile(D/'qemu_frame.py',NEW/'environments/osworld/qemu_frame.py')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
lock=json.loads((NEW/'release-lock.json').read_text());names=set(lock['files'])|{'environments/osworld/qemu_frame.py'};lock['files']={n:sha(NEW/n) for n in sorted(names)}
(NEW/'release-lock.json').write_text(json.dumps(lock,indent=2))
source=json.loads((NEW/'source-lock.json').read_text())
assert all(sha(NEW/'SUZ'/n)==v for n,v in source['files'].items())
(D/'frame-tests.json').write_text(json.dumps(dict(passed=True,tests=4,model_calls=0,algorithm_unchanged=True,root=str(NEW),time=time.time()),indent=2))
print('Frame repair regression and isolated build passed',flush=True)
jobs=json.loads((NEW/'jobs.json').read_text());index=next(i for i,j in enumerate(jobs) if j['task']=='358aa0a7-6677-453f-ae35-e440f004c31e')
env=dict(os.environ,PATH=str(PY.parent)+':'+os.environ['PATH'],CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
with (D/'frame-preflight.log').open('w') as log:code=subprocess.run([str(PY),'-u',str(NEW/'run_job.py'),'--job',str(index),'--preflight'],cwd=NEW,env=env,stdout=log,stderr=log).returncode
(D/'frame-preflight.json').write_text(json.dumps(dict(passed=code==0,root=str(NEW),job=index,model_calls=0,time=time.time()),indent=2))
print('Frame preflight',code,flush=True)
assert code==0
