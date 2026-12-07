"""Official grading of retained Android data; never initializes or solves task."""
import json,pathlib,sys,time
sys.path[:0]=['/recovery','/opt/harness']
from environments import boot_android
from android_controller import load_environment
from instance_codec import decode
from deadline_guard import evaluate
OUT=pathlib.Path('/output');spec=json.loads(pathlib.Path('/task.json').read_text());emu=None;env=None
try:
 emu=boot_android(OUT);env=load_environment()
 from clipper_guard import install
 install()
 from android_world import registry
 cls=registry.TaskRegistry().get_registry(registry.TaskRegistry.ANDROID_WORLD_FAMILY)[spec['class']]
 task=cls(decode(spec['params']))
 # Deliberately omit initialize_task/reset: retained solution data must survive.
 class Score:
  def evaluate(self):return float(task.is_successful(env))
 score=evaluate(Score(),300)
 (OUT/'recovered-grading.json').write_text(json.dumps(dict(task_id=spec['id'],official_score=score,
  recovered_grading=True,extra_model_calls=0,task_reinitialized=False,clipboard_not_written=True,time=time.time()),indent=2))
finally:
 if env:env.close()
 if emu:
  emu.terminate()
  try:emu.wait(timeout=30)
  except Exception:emu.kill()
