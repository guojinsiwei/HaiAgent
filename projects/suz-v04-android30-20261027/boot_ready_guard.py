"""Read-only storage/service readiness before any official task initialization."""
import json,pathlib,subprocess,time
from anr_setup_guard import wait_button
def wait_ready(directory,timeout=240):
 from ui_capture import fresh_xml
 deadline=time.monotonic()+timeout;stable=0;events=[]
 while time.monotonic()<deadline:
  probe=subprocess.run(['adb','-s','emulator-5554','shell','ls','-A','/storage/emulated/0/'],capture_output=True,text=True,timeout=20)
  try:point=wait_button(fresh_xml())
  except Exception:point=None;stable=0
  if point:
   subprocess.run(['adb','-s','emulator-5554','shell','input','tap',str(point[0]),str(point[1])],check=True,timeout=20)
   stable=0;events.append(dict(time=time.time(),event='system_anr_wait_during_boot'))
  elif probe.returncode==0:stable+=1
  else:stable=0;events.append(dict(time=time.time(),event='storage_not_ready',stderr=probe.stderr[-200:]))
  if stable>=3:
   pathlib.Path(directory,'boot-readiness.json').write_text(json.dumps(dict(passed=True,stable_samples=stable,events=events,model_calls=0),indent=2));return
  time.sleep(4)
 raise TimeoutError('Android storage/system readiness failed before task initialization; no model call sent')
