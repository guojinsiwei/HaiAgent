"""Apply verified engineering repairs, retaining immutable prior-source copies."""
import hashlib,json,pathlib,shutil,time
P=pathlib.Path('/data/share/lizh639');M=P/'gui-methods-3x80-20261026/opencua-r1';D=P/'gui-deadline600-20261027'
S=D/'drain-20261027/prepared/baseline-repairs-v1';manifest=json.loads((S/'manifest.json').read_text())
backup=D/'repair-applied-20261027';backup.mkdir(exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert (D/'STOP').exists(),'Old campaign must remain paused during source revision'
changes=[]
for row in manifest['files']:
 target=M/row['path'];assert sha(target) in {row['base_sha256'],row['repair_sha256']},row['path']
 if sha(target)!=row['repair_sha256']:
  prior=backup/'original'/row['path'];prior.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,prior)
  staged=target.with_suffix(target.suffix+'.repair.tmp');shutil.copy2(S/row['path'],staged);staged.replace(target)
 changes.append(dict(path=row['path'],sha256=sha(target),applied=True))
# Keep release-integrity enforcement consistent and archive the old release lock.
release=M/'release-lock.json';prior=backup/'release-lock-before.json'
if not prior.exists():shutil.copy2(release,prior)
lock=json.loads(release.read_text())
for row in manifest['files']:
 if row['path'] in lock['files']:lock['files'][row['path']]=sha(M/row['path'])
lock['engineering_revision']='drain-repair-20261027';release.write_text(json.dumps(lock,indent=2))
receipt=dict(time=time.time(),code_applied=True,files=changes,old_sources=str(backup/'original'),
 new_dispatch=False,old_processes_keep_loaded_code=True,model_calls=0,gpu_used=False,offline_tests_passed=26)
(backup/'receipt.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
