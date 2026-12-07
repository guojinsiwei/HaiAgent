"""One zero-model CPU preflight with explicit QEMU user-network forwarding."""
import importlib.util,json,os,pathlib,sys,time
P=pathlib.Path('/data/share/lizh639');C=P/'osworld-usernet-probe-r5-20261028';C.mkdir(exist_ok=True)
F=P/'gui-methods-transport-r2-20261027/opencua-r1';ROOT=F/'environments/osworld/asm';Q=P/'suz-two-bench-unbounded-20261027'
sys.path[:0]=[str(ROOT),str(F)]
os.environ.update(CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OSWORLD_RECORDING_UPDATE='off',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
state=dict(started=time.time(),passed=False,model_calls=0,cpu_only=True,experimental_probe_only=True,checks=[])
def save():(C/'probe-status.json').write_text(json.dumps(state,indent=2))
save()
try:
 text=(ROOT/'environment.py').read_text().replace('ROOT=Path(__file__).resolve().parent','ROOT=Path('+repr(str(ROOT))+')')
 marker="            self.environment['RAM_SIZE']='6G'";assert marker in text
 text=text.replace(marker,marker+"\n            self.environment['NETWORK']='user'\n            self.environment['USER_PORTS']='5000,9222,8080'")
 text=text.replace("'experiment':'gui-methods-transport-r2-20261027'","'experiment':'osworld-usernet-probe-r5-20261028'")
 module_path=C/'environment.py';compile(text,str(module_path),'exec');module_path.write_text(text)
 spec=importlib.util.spec_from_file_location('usernet_environment',module_path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 import runtime_guard
 runtime_guard.CONTROL=C/'cold-start'
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from adapters.runtime_preflight import verify_runtime
 (C/'probe-contract.json').write_text(json.dumps(dict(network='user',forwarded_guest_ports=[5000,9222,8080],guest_ram_gib=6,host_mem_limit_gib=8,base_disk_unchanged=True,virtual_disk_and_storage_unchanged=True,no_dnsmasq_or_inotify_required=True,no_host_sysctl_changes=True,model_calls=0),indent=2))
 for task in ['035f41ba-6653-43ab-aa63-c86d449d62e5','8b1ce5f2-59d2-4dcc-b0b0-666a714b9a14']:
  out=C/'preflights'/task;assert not out.exists(),'Existing probe preserved, do not repeat';out.mkdir(parents=True)
  verify_runtime(out);task_config=json.loads((Q/'environments/osworld/tasks'/(task+'.json')).read_text());prefetch(task_config)
  cache=prepare_cache(ROOT/'assets',out/'cache',task);env=module.make_environment(cache)
  try:
   obs=env.reset(task_config=task_config);assert obs['screenshot']
   for _ in range(3):obs,_,_,_=env.step('pyautogui.moveTo(1, 1)',pause=1);assert obs['screenshot']
   score=env.evaluate();assert isinstance(score,(float,int)) and 0<=score<=1
   row=dict(task=task,passed=True,model_calls=0,actions=3,official_grader_worked=True,time=time.time());state['checks'].append(row);(out/'receipt.json').write_text(json.dumps(row,indent=2));save()
  finally:env.close()
 state.update(passed=True,finished=time.time());save()
except Exception as exc:
 state.update(error_type=type(exc).__name__,error=str(exc)[:500],finished=time.time());save();raise
