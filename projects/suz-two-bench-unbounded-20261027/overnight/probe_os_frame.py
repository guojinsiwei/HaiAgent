"""Zero-model control/visual/official-grading check using actual QEMU frames."""
import importlib.util,json,os,pathlib,sys,time
P=pathlib.Path('/data/share/lizh639');C=P/'osworld-frame-probe-r6-20261028';C.mkdir(exist_ok=True)
F=P/'gui-methods-transport-r2-20261027/opencua-r1';ROOT=F/'environments/osworld/asm';Q=P/'suz-two-bench-unbounded-20261027'
sys.path[:0]=[str(C),str(ROOT),str(F)]
os.environ.update(CUDA_VISIBLE_DEVICES='',NVIDIA_VISIBLE_DEVICES='void',OSWORLD_RECORDING_UPDATE='off',OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1')
state=dict(started=time.time(),passed=False,model_calls=0,cpu_only=True,experimental_probe_only=True,checks=[])
def save():(C/'probe-status.json').write_text(json.dumps(state,indent=2))
save()
try:
 text=(ROOT/'environment.py').read_text().replace('ROOT=Path(__file__).resolve().parent','ROOT=Path('+repr(str(ROOT))+')')
 marker="            self.environment['RAM_SIZE']='6G'";assert marker in text
 text=text.replace(marker,marker+"\n            self.environment['NETWORK']='user'\n            self.environment['USER_PORTS']='5000,9222,8080'")
 text=text.replace("'experiment':'gui-methods-transport-r2-20261027'","'experiment':'osworld-frame-probe-r6-20261028'")
 start=text.index('        def wait_ready(self,timeout=1200):')
 end=text.index('        DockerProvider._wait_for_vm_ready=wait_ready',start)
 text=text[:start]+'''        def wait_ready(self,timeout=1200):
            import requests,time,json
            from qemu_frame import capture_frame
            started=time.monotonic();stable=0;samples=[]
            while time.monotonic()-started<timeout:
                try:
                    response=requests.get(f'http://127.0.0.1:{self.server_port}/platform',timeout=(4,8))
                    response.raise_for_status();frame=capture_frame(self.container);stable+=1
                    samples.append(dict(seconds=time.monotonic()-started,control_ready=True,frame_bytes=len(frame)))
                    if stable>=3:
                        Path(type(self)._repair1_readiness_cache,'vm-frame-readiness.json').write_text(json.dumps(dict(passed=True,model_calls=0,samples=samples)))
                        return True
                except Exception as exc:stable=0;samples.append(dict(seconds=time.monotonic()-started,error=type(exc).__name__))
                time.sleep(3)
            raise TimeoutError('Control API and VM display did not become ready')
'''+text[end:]
 marker='    return env';assert marker in text
 text=text.replace(marker,"    from qemu_frame import capture_frame\n    env.controller.get_screenshot=lambda: capture_frame(env.provider.container)\n"+marker)
 module_path=C/'environment.py';compile(text,str(module_path),'exec');module_path.write_text(text)
 spec=importlib.util.spec_from_file_location('frame_environment',module_path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
 import runtime_guard
 runtime_guard.CONTROL=C/'cold-start'
 from cache_assets import prefetch
 from grading_cache import prepare_cache
 from adapters.runtime_preflight import verify_runtime
 (C/'probe-contract.json').write_text(json.dumps(dict(screenshot_source='same VM QEMU actual display PNG',guest_screenshot_route_bypassed=True,cursor_overlay=False,network='user',ports=[5000,9222,8080],guest_ram_gib=6,host_mem_limit_gib=8,base_disk_unchanged=True,storage_unchanged=True,official_setup_actions_grader_unchanged=True,model_calls=0),indent=2))
 for task in ['035f41ba-6653-43ab-aa63-c86d449d62e5','8b1ce5f2-59d2-4dcc-b0b0-666a714b9a14']:
  out=C/'preflights'/task;assert not out.exists(),'Previous probe preserved';out.mkdir(parents=True)
  verify_runtime(out);task_config=json.loads((Q/'environments/osworld/tasks'/(task+'.json')).read_text());prefetch(task_config)
  cache=prepare_cache(ROOT/'assets',out/'cache',task);env=module.make_environment(cache)
  try:
   obs=env.reset(task_config=task_config);assert obs['screenshot'];(out/'initial.png').write_bytes(obs['screenshot'])
   for index in range(3):
    obs,_,_,_=env.step('pyautogui.moveTo(1, 1)',pause=1);assert obs['screenshot'];(out/('step-'+str(index)+'.png')).write_bytes(obs['screenshot'])
   score=env.evaluate();assert isinstance(score,(float,int)) and 0<=score<=1
   row=dict(task=task,passed=True,model_calls=0,actions=3,official_grader_worked=True,time=time.time());state['checks'].append(row);(out/'receipt.json').write_text(json.dumps(row,indent=2));save()
  finally:env.close()
 state.update(passed=True,finished=time.time());save()
except Exception as exc:
 state.update(error_type=type(exc).__name__,error=str(exc)[:500],finished=time.time());save();raise
