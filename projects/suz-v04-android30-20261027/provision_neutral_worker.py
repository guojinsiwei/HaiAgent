"""Official app setup only, without task instances, answers or model access."""
import pathlib,sys,json,subprocess
sys.path[:0]=['/neutral','/opt/harness']
from environments import boot_android
from android_controller import load_environment
from android_world.env.setup_device import setup
from android_world.env import adb_utils
from android_world.task_evals.utils import sqlite_utils
OUT=pathlib.Path('/output');emu=None;env=None;completed=[]
try:
 emu=boot_android(OUT);env=load_environment()
 for name in ['pro expense','retro music','clipper','simple sms messenger']:
  cls=setup.get_app_mapping(name);assert cls is not None
  cls.setup(env);completed.append(name)
  (OUT/'setup-progress.json').write_text(json.dumps(dict(completed_apps=completed,model_calls=0),indent=2))
 assert sqlite_utils.table_exists('expense','/data/data/com.arduia.expense/databases/accounting.db',env)
 adb_utils.set_clipboard_contents('~~~RESET~~~',env.controller)
 assert adb_utils.get_clipboard_contents(env.controller)=='~~~RESET~~~'
 env.reset(go_home=True)
 (OUT/'neutral-setup.json').write_text(json.dumps(dict(passed=True,official_setup_only=True,
  completed_apps=completed,expense_schema_ready=True,clipper_roundtrip=True,task_instances_initialized=0,model_calls=0),indent=2))
finally:
 if env:env.close()
 if emu:
  subprocess.run(['adb','-s','emulator-5554','emu','kill'],timeout=20,check=False)
  try:emu.wait(timeout=30)
  except Exception:emu.terminate();emu.wait(timeout=30)
