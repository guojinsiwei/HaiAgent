import pathlib,json,shutil,docker,time
P=pathlib.Path('/data/share/lizh639');N=P/'suz-v04-android30-20261027';T=N/'environments/expense-diagnostic'
OUT=N/'validation/neutral-image';OUT.mkdir(exist_ok=True);SOURCE=N/'neutral-provision';SOURCE.mkdir(exist_ok=True)
for name in ['provision_neutral_worker.py','clipper_guard.py','stable_setup_click.py','anr_setup_guard.py','storage_operation_guard.py']:shutil.copy2(N/name,SOURCE/name)
c=docker.from_env(timeout=300)
worker=c.containers.create('opencua-android116-repair1:20261026',name='suz-v04-neutral-provision-20261027',
 command=['python','-u','/neutral/provision_neutral_worker.py'],runtime='runc',mem_limit='10g',nano_cpus=8_000_000_000,
 devices=['/dev/kvm:/dev/kvm:rwm'],labels={'owner':'lizh639','experiment':'suz-v04-neutral-app-setup'},
 volumes={str(SOURCE):{'bind':'/neutral','mode':'ro'},str(T/'harness'):{'bind':'/opt/harness','mode':'ro'},
  str(N/'SUZ'):{'bind':'/suz-source','mode':'ro'},str(OUT):{'bind':'/output','mode':'rw'}},
 environment={'CUDA_VISIBLE_DEVICES':'','NVIDIA_VISIBLE_DEVICES':'void','PYTHONPATH':'/suz-source:/neutral:/opt/harness'})
assert not worker.attrs['HostConfig'].get('DeviceRequests');worker.start()
(OUT/'container.json').write_text(json.dumps(dict(id=worker.id,api_key_mounted=False,model_calls=0),indent=2))
result=worker.wait(timeout=1500);(OUT/'container.log').write_bytes(worker.logs());assert result['StatusCode']==0,result
receipt=json.loads((OUT/'neutral-setup.json').read_text());assert receipt['passed'] and receipt['model_calls']==0
image=worker.commit(repository='suz-v04-android-neutral-ready',tag='20261027',pause=False)
receipt.update(image=image.id,tag='suz-v04-android-neutral-ready:20261027',time=time.time())
(OUT/'image-ready.json').write_text(json.dumps(receipt,indent=2));print(json.dumps(receipt))
