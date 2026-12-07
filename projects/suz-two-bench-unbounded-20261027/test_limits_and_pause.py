import io,json,os,pathlib,sys,tempfile,threading,time,unittest,urllib.error
from unittest.mock import patch
P=pathlib.Path('/data/share/lizh639');Q=P/'suz-two-bench-unbounded-20261027'
os.chdir(Q/'SUZ')
sys.path[:0]=[str(Q/'SUZ'),str(Q/'SUZ/tests')]
from python.runtime import MeteredClient,RunStop
from python.suz_agent import SUZAgent
from python.provider_pause import wait_while_held,current_key
from test_runtime import configuration,response
from test_five_roles import screenshot
MAX=2**53-1

class Tests(unittest.TestCase):
 def agent(self,tmp,answers,steps):
  cfg=configuration();cfg.update(mode='opencua_baseline',max_steps=steps,external_vlm_adapter=True,coordinate_type='absolute')
  values=iter(answers);meter=MeteredClient(cfg,tmp,sender=lambda _:response(next(values)))
  a=SUZAgent(cfg,tmp,client=meter);self.addCleanup(a.close);return a
 def action(self,code):return '## Thought:\nUse visible control.\n## Action:\nContinue.\n```python\n'+code+'\n```'
 def test_last_allowed_normal_action_is_executed(self):
  with tempfile.TemporaryDirectory() as tmp:
   a=self.agent(tmp,[self.action('pyautogui.click(10, 10)')]*2,2)
   for n in range(2):self.assertEqual(a.predict('inspect',{'screenshot':screenshot(n)})[1],['pyautogui.click(10, 10)'])
 def test_success_at_old_boundary_is_not_converted_to_fail(self):
  with tempfile.TemporaryDirectory() as tmp:
   a=self.agent(tmp,[self.action('pyautogui.click(10, 10)'),self.action('computer.terminate(status="success")')],2)
   a.predict('inspect',{'screenshot':screenshot(0)})
   self.assertEqual(a.predict('inspect',{'screenshot':screenshot(1)})[1],['DONE'])
 def test_configured_release_continues_past_old_step_cap(self):
  with tempfile.TemporaryDirectory() as tmp:
   a=self.agent(tmp,[self.action('pyautogui.click(10, 10)')]*11,MAX)
   for n in range(11):self.assertNotEqual(a.predict('inspect',{'screenshot':screenshot(n)})[1],['FAIL'])
 def meter_config(self):return dict(budget_cny=8,input_cny_per_million=.01,output_cny_per_million=.01,max_requests=MAX,max_seconds=MAX,max_input_tokens=1000,max_output_tokens=100,initial_output_tokens=50,truncation_recovery_tokens=100,clock_start_at_first_request=False)
 def test_old_400_request_and_two_hour_caps_removed(self):
  with tempfile.TemporaryDirectory() as tmp:
   meter=MeteredClient(self.meter_config(),tmp,sender=lambda _:response('{}'));meter.start-=8000
   for _ in range(401):self.assertEqual(meter.complete('solver',dict(messages=[],max_tokens=50)),'{}')
   self.assertEqual(len(meter.calls),401)
 def test_money_cap_still_blocks_before_any_request(self):
  with tempfile.TemporaryDirectory() as tmp:
   cfg=self.meter_config();cfg['budget_cny']=.000000001
   meter=MeteredClient(cfg,tmp,sender=lambda _:self.fail('must not send'))
   with self.assertRaises(RunStop):meter.complete('solver',dict(messages=[],max_tokens=50))
   self.assertEqual(len(meter.calls),0)
 def test_pause_sends_nothing_and_reloads_key_after_release(self):
  with tempfile.TemporaryDirectory() as tmp:
   hold=pathlib.Path(tmp)/'hold.json';key=pathlib.Path(tmp)/'key';hold.write_text('{}');key.write_text('fixture-old')
   cfg=dict(provider_hold_file=str(hold),provider_key_file=str(key));seen=[]
   t=threading.Thread(target=lambda:(wait_while_held(cfg),seen.append(current_key(cfg))))
   t.start();time.sleep(.1);self.assertTrue(t.is_alive());self.assertEqual(seen,[])
   key.write_text('fixture-new');hold.unlink();t.join(2);self.assertEqual(seen,['fixture-new'])
 def test_provider_rejection_keeps_task_waiting_then_uses_replaced_key(self):
  from python import runtime
  class Reply(io.BytesIO):
   headers={'Content-Type':'application/json'}
  with tempfile.TemporaryDirectory() as tmp:
   hold=pathlib.Path(tmp)/'hold.json';key=pathlib.Path(tmp)/'key';key.write_text('fixture-old')
   cfg=self.meter_config();cfg.update(allow_live=True,base_url='https://fixture.invalid',bounded_response_recovery=True,provider_hold_file=str(hold),provider_key_file=str(key))
   meter=MeteredClient(cfg,tmp);meter.verified_models.add('fixture');headers=[];answers=[];errors=[]
   def send(request,**kwargs):
    headers.append(request.get_header('Authorization'))
    if len(headers)==1:raise urllib.error.HTTPError(request.full_url,402,'fixture credit exhausted',{},io.BytesIO(b'{}'))
    return Reply(json.dumps(response('{}')).encode())
   def execute():
    try:answers.append(meter.complete('solver',dict(model='fixture',messages=[],max_tokens=50)))
    except BaseException as exc:errors.append(str(exc))
   with patch.object(runtime.urllib.request,'urlopen',side_effect=send):
    t=threading.Thread(target=execute);t.start();deadline=time.monotonic()+3
    while not hold.exists() and time.monotonic()<deadline:time.sleep(.02)
    self.assertTrue(hold.exists());self.assertTrue(t.is_alive());self.assertEqual(len(headers),1)
    key.write_text('fixture-new');hold.unlink();t.join(6)
   self.assertFalse(t.is_alive());self.assertEqual(errors,[]);self.assertEqual(answers,['{}'])
   self.assertEqual(headers,['Bearer fixture-old','Bearer fixture-new'])
   self.assertEqual(meter.calls[1]['status'],'reserved');self.assertEqual(meter.calls[2]['status'],'settled')

if __name__=='__main__':unittest.main(verbosity=2)
