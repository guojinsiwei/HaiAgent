import json,pathlib,sys,tempfile,time,types,unittest
from unittest.mock import patch
P=pathlib.Path('/data/share/lizh639');N=P/'suz-v04-android30-20261027';M=P/'gui-methods-3x80-20261026/opencua-r1'
sys.path[:0]=[str(N),str(M)]
from deadline_guard import evaluate
from infra.runtime import MeteredClient,RunStop
import clipper_guard

class RepairTests(unittest.TestCase):
 def test_official_grading_deadline_interrupts_and_restores_alarm(self):
  import signal
  original=signal.getsignal(signal.SIGALRM)
  with self.assertRaises(TimeoutError):evaluate(types.SimpleNamespace(evaluate=lambda:time.sleep(1)),.02)
  self.assertEqual(signal.getsignal(signal.SIGALRM),original)
  self.assertEqual(evaluate(types.SimpleNamespace(evaluate=lambda:0.5),1),.5)
 def config(self):return dict(budget_cny=8,input_cny_per_million=1,output_cny_per_million=1,max_requests=10,max_input_tokens=4096,max_output_tokens=1024,max_seconds=5,clock_start_at_first_request=True)
 def sender(self,payload):return dict(usage=dict(prompt_tokens=100,completion_tokens=10),choices=[dict(finish_reason='stop',message=dict(content='{}'))])
 def test_boot_wait_excluded_once_but_model_deadline_still_enforced(self):
  with tempfile.TemporaryDirectory() as tmp:
   client=MeteredClient(self.config(),tmp,sender=self.sender);client.start-=100
   self.assertEqual(client.complete('test',dict(messages=[])),'{}')
   self.assertTrue((pathlib.Path(tmp)/'model-clock-start.json').exists());client.start-=100
   with self.assertRaisesRegex(RunStop,'wall-time'):client.complete('test',dict(messages=[]))
   self.assertEqual(len(client.calls),1)
 def test_request_limit_survives_clock_start_change(self):
  with tempfile.TemporaryDirectory() as tmp:
   cfg=self.config();cfg['max_requests']=1;client=MeteredClient(cfg,tmp,sender=self.sender)
   client.complete('test',dict(messages=[]))
   with self.assertRaisesRegex(RunStop,'request limit'):client.complete('test',dict(messages=[]))
 def test_clipper_recovery_preserves_real_contents_and_is_bounded(self):
  adb=types.ModuleType('android_world.env.adb_utils');tools=types.ModuleType('android_world.env.tools');events=[];attempts=[]
  def read(controller):
   attempts.append(1)
   if len(attempts)==1:raise RuntimeError('Clipper app must be in the foreground')
   return 'actual final clipboard'
  adb.get_clipboard_contents=read;adb.launch_app=lambda name,c:events.append(('launch',name))
  class Tool:
   def __init__(self,env):pass
   def click_element(self,text):events.append(('permission',text))
  tools.AndroidToolController=Tool
  class Controller:
   screens=iter(['Continue','OK','Clipboard'])
   def get_ui_elements(self):return [types.SimpleNamespace(text=next(self.screens))]
  modules={'android_world':types.ModuleType('android_world'),'android_world.env':types.ModuleType('android_world.env'),'android_world.env.adb_utils':adb,'android_world.env.tools':tools}
  with patch.dict(sys.modules,modules),patch.object(clipper_guard.time,'sleep',lambda *_:None):
   clipper_guard.install();self.assertEqual(adb.get_clipboard_contents(Controller()),'actual final clipboard')
  self.assertEqual(len(attempts),2);self.assertEqual(events,[('launch','clipper'),('permission','Continue'),('permission','OK')])
 def test_clipper_unrelated_errors_are_not_hidden(self):
  adb=types.ModuleType('android_world.env.adb_utils');adb.get_clipboard_contents=lambda c:(_ for _ in ()).throw(RuntimeError('actual transport failure'))
  modules={'android_world':types.ModuleType('android_world'),'android_world.env':types.ModuleType('android_world.env'),'android_world.env.adb_utils':adb}
  with patch.dict(sys.modules,modules):
   clipper_guard.install()
   with self.assertRaisesRegex(RuntimeError,'actual transport failure'):adb.get_clipboard_contents(object())

if __name__=='__main__':unittest.main(verbosity=2)
