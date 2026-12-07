import pathlib,sys,types,unittest
from unittest.mock import patch
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
import stable_setup_click,anr_setup_guard,storage_operation_guard
def modules(actuation=None,adb=None):
 result={'android_world':types.ModuleType('android_world'),'android_world.env':types.ModuleType('android_world.env')}
 if actuation:result['android_world.env.actuation']=actuation
 if adb:result['android_world.env.adb_utils']=adb
 action=types.ModuleType('android_world.env.json_action');action.JSONAction=lambda **x:types.SimpleNamespace(**x)
 result['android_world.env.json_action']=action;return result
class Tests(unittest.TestCase):
 def test_search_and_click_use_exact_same_snapshot(self):
  act=types.ModuleType('android_world.env.actuation');frames=[['other','target'],['only-other']];seen=[]
  act._find_target_element=lambda elements,text,case:(elements.index('target'),0)
  act.execute_adb_action=lambda action,elements,size,env:seen.append((action.index,elements))
  class Controller:
   reads=0
   def get_ui_elements(self):self.reads+=1;return frames[self.reads-1]
  env=Controller()
  with patch.dict(sys.modules,modules(actuation=act)):
   stable_setup_click.install();act.find_and_click_element('target',env)
  self.assertEqual(env.reads,1);self.assertEqual(seen,[(1,frames[0])]);self.assertIs(seen[0][1],frames[0])
 def test_anr_filter_never_clicks_task_wait_buttons(self):
  good='''<hierarchy><node package="android" resource-id="android:id/alertTitle" text="Process system isn't responding"/><node package="android" resource-id="android:id/aerr_wait" bounds="[10,20][30,40]"/></hierarchy>'''
  self.assertEqual(anr_setup_guard.wait_button(good),(20,30))
  self.assertIsNone(anr_setup_guard.wait_button(good.replace('Process system', 'A task app')))
  self.assertIsNone(anr_setup_guard.wait_button(good.replace('android:id/aerr_wait','app:id/wait')))
 def test_storage_guard_never_replays_a_mutating_command(self):
  adb=types.ModuleType('android_world.env.adb_utils');calls=[];probes=[]
  def call(*args,**kwargs):calls.append(args);raise RuntimeError('ambiguous write failure')
  adb.issue_generic_request=call
  def probe(*args,**kwargs):probes.append(args);return types.SimpleNamespace(returncode=0)
  with patch.dict(sys.modules,modules(adb=adb)),patch.object(storage_operation_guard.subprocess,'run',probe),patch.object(storage_operation_guard.time,'sleep',lambda *_:None):
   storage_operation_guard.install()
   with self.assertRaisesRegex(RuntimeError,'ambiguous write'):adb.issue_generic_request(['push','source','/sdcard/Music/test.mp3'],object())
  self.assertEqual(len(calls),1);self.assertEqual(len(probes),4)
if __name__=='__main__':unittest.main(verbosity=2)
