"""Read-only readiness before official SD-card filesystem commands."""
import subprocess,time
def install():
 from android_world.env import adb_utils
 if getattr(adb_utils,'_suz_storage_readiness',False):return
 original=adb_utils.issue_generic_request
 def guarded(command,env,*args,**kwargs):
  if any(token in str(command) for token in ['/sdcard','/storage/emulated']):
   deadline=time.monotonic()+90;stable=0
   while time.monotonic()<deadline:
    a=subprocess.run(['adb','-s','emulator-5554','shell','ls','-A','/storage/emulated/0/'],capture_output=True,timeout=15)
    b=subprocess.run(['adb','-s','emulator-5554','shell','ls','-A','/sdcard/'],capture_output=True,timeout=15)
    stable=stable+1 if a.returncode==b.returncode==0 else 0
    if stable>=2:break
    time.sleep(2)
   else:raise TimeoutError('Android shared storage unavailable before official filesystem operation')
  return original(command,env,*args,**kwargs)
 adb_utils.issue_generic_request=guarded;adb_utils._suz_storage_readiness=True
