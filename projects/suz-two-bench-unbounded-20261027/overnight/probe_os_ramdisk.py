"""One isolated CPU boot/GUI/grading probe; never dispatches paid tasks."""
import hashlib,importlib.util,io,json,os,pathlib,subprocess,sys,tarfile,time
P=pathlib.Path('/data/share/lizh639');C=P/'osworld-storage-probe-r4-20261028';C.mkdir(exist_ok=True)
F=P/'gui-methods-transport-r2-20261027/opencua-r1';ROOT=F/'environments/osworld/asm';Q=P/'suz-two-bench-unbounded-20261027'
sys.path[:0]=[str(ROOT),str(F)]
os.environ.update(CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OSWORLD_RECORDING_UPDATE='off',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
state=dict(started=time.time(),passed=False,model_calls=0,cpu_only=True,experimental_probe_only=True,checks=[])
def save():
 (C/'probe-status.json').write_text(json.dumps(state,indent=2))
save()
try:
 import docker
 client=docker.from_env(timeout=60)
 # Read a trusted existing image script from our retained failed VM.
 source=client.containers.get('bc4a5f8e2fba3e1a4fa66c391070cf6c54adf0cba58034c5a227da6d076833e9')
 blocks,_=source.get_archive('/run/install.sh');archive=tarfile.open(fileobj=io.BytesIO(b''.join(blocks)));member=next(m for m in archive if m.isfile());original=archive.extractfile(member).read().decode()
 assert 'qemu-img create -f qcow2 -b /System.qcow2 -F qcow2 /boot.qcow2' in original
 patched=original.replace('qemu-img create -f qcow2 -b /System.qcow2 -F qcow2 /boot.qcow2','qemu-img create -f qcow2 -b /System.qcow2 -F qcow2 /storage/boot.qcow2')
 script=C/'install.sh';script.write_text(patched)
 text=(ROOT/'environment.py').read_text().replace('ROOT=Path(__file__).resolve().parent','ROOT=Path('+repr(str(ROOT))+')')
 text=text.replace("mem_limit='8g'","mem_limit='16g',tmpfs={'/storage':'rw,nosuid,size=64g,mode=755'}")
 marker="            kwargs['environment']={**kwargs.get('environment',{}),'NVIDIA_VISIBLE_DEVICES':'void','CUDA_VISIBLE_DEVICES':''}"
 assert marker in text
 text=text.replace(marker,"            kwargs['volumes']={**kwargs.get('volumes',{}),"+repr(str(script))+":{'bind':'/run/install.sh','mode':'ro'}}\n"+marker)
 text=text.replace("'experiment':'gui-methods-transport-r2-20261027'","'experiment':'osworld-storage-probe-r4-20261028'")
 compile(text,'isolated_ramdisk_environment','exec');module_path=C/'environment.py';module_path.write_text(text)
 module_spec=importlib.util.spec_from_file_location('ramdisk_environment',module_path);module=importlib.util.module_from_spec(module_spec);module_spec.loader.exec_module(module)
 import runtime_guard
 runtime_guard.CONTROL=C/'cold-start'
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from adapters.runtime_preflight import verify_runtime
 (C/'probe-contract.json').write_text(json.dumps(dict(original_script_sha256=hashlib.sha256(original.encode()).hexdigest(),patched_script_sha256=hashlib.sha256(patched.encode()).hexdigest(),base_disk_unchanged=True,guest_virtual_disk_unchanged=True,guest_ram_gib=6,host_mem_limit_gib=16,private_tmpfs_max_gib=64,no_shared_daemon_or_kernel_changes=True,model_calls=0),indent=2))
 for task in ['035f41ba-6653-43ab-aa63-c86d449d62e5','8b1ce5f2-59d2-4dcc-b0b0-666a714b9a14']:
  out=C/'preflights'/task
  assert not out.exists(),'Preserve previous probe; do not automatically repeat'
  out.mkdir(parents=True);verify_runtime(out)
  specification=json.loads((Q/'environments/osworld/tasks'/(task+'.json')).read_text());prefetch(specification)
  cache=prepare_cache(ROOT/'assets',out/'cache',task)
  env=module.make_environment(cache)
  try:
   obs=env.reset(task_config=specification);assert obs['screenshot']
   for _ in range(3):
    obs,_,_,_=env.step('pyautogui.moveTo(1, 1)',pause=1);assert obs['screenshot']
   score=env.evaluate();assert isinstance(score,(float,int)) and 0<=score<=1
   row=dict(task=task,passed=True,model_calls=0,actions=3,official_grader_worked=True,time=time.time());state['checks'].append(row);(out/'receipt.json').write_text(json.dumps(row,indent=2));save()
  finally:env.close()
 state.update(passed=True,finished=time.time());save()
except Exception as exc:
 state.update(error_type=type(exc).__name__,error=str(exc)[:500],finished=time.time());save();raise
