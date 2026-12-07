import json,pathlib,shutil,time,docker
P=pathlib.Path('/data/share/lizh639');N=P/'suz-v04-android30-20261027';H=P/'gui-methods-3x80-20261026/opencua-r1/environments/androidworld/agent_s1_fixed'
out=H/'runs/androidworld/agent_s1_fixed/androidworld-SystemCopyToClipboard';result=json.loads((out/'result.json').read_text())
assert result.get('official_score') is None and 'Clipper' in result.get('grading_error','')
deployment=json.loads((out/'deployment.json').read_text());client=docker.from_env(timeout=300);original=client.containers.get(deployment['worker'])
assert original.status=='exited' and original.attrs['Config']['Labels']['owner']=='lizh639'
target=out/'grading-recovery-20261027';target.mkdir(exist_ok=True)
script=N/'clipper-recovery';script.mkdir(exist_ok=True)
for name in ['clipper_score_worker.py','clipper_guard.py','deadline_guard.py']:shutil.copy2(N/name,script/name)
tag='lizh639-clipper-score-recovery:20261027'
try:image=client.images.get(tag)
except docker.errors.ImageNotFound:image=original.commit(repository='lizh639-clipper-score-recovery',tag='20261027',pause=False)
worker=client.containers.create(image.id,command=['python','-u','/recovery/clipper_score_worker.py'],
 name='lizh639-clipper-score-recovery-20261027',runtime='runc',mem_limit='6g',nano_cpus=3_000_000_000,
 labels={'owner':'lizh639','experiment':'clipper-score-only-recovery'},devices=['/dev/kvm:/dev/kvm:rwm'],
 volumes={str(script):{'bind':'/recovery','mode':'ro'},str(H/'harness'):{'bind':'/opt/harness','mode':'ro'},
  str(out/'task.json'):{'bind':'/task.json','mode':'ro'},str(target):{'bind':'/output','mode':'rw'}},
 environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void','PYTHONPATH':'/recovery:/opt/harness'})
assert not worker.attrs['HostConfig'].get('DeviceRequests');worker.start()
(target/'recovery-container.json').write_text(json.dumps(dict(original=original.id,recovery=worker.id,model_calls=0,original_retained=True),indent=2))
exit_info=worker.wait(timeout=900);(target/'container.log').write_bytes(worker.logs())
assert exit_info['StatusCode']==0,exit_info
record=json.loads((target/'recovered-grading.json').read_text());assert record['extra_model_calls']==0
shutil.copy2(out/'result.json',target/'original-result.json')
result['official_score']=record['official_score'];result['prior_grading_error']=result.pop('grading_error');result.update(recovered_grading=True,recovery=str(target),extra_model_calls=0)
(out/'result.json').write_text(json.dumps(result,indent=2));(out/'recovered-grading.json').write_text(json.dumps(record,indent=2))
print(json.dumps(record))
