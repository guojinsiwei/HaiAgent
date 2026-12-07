import io,json,pathlib,sys,tempfile,unittest,urllib.error
from unittest.mock import patch
M=pathlib.Path('/data/share/lizh639/gui-methods-3x80-20261026/opencua-r1');sys.path.insert(0,str(M))
from infra import runtime
def error(code='1210',kind='upstream_error'):
 return urllib.error.HTTPError('https://unit.invalid/chat/completions',400,'bad',{},io.BytesIO(json.dumps(dict(error=dict(code=code,type=kind,message='fixture'))).encode()))
class Response(io.BytesIO):
 headers={'Content-Type':'application/json'}
 def __init__(self):super().__init__(json.dumps(dict(usage=dict(prompt_tokens=10,completion_tokens=5),choices=[dict(finish_reason='stop',message=dict(content='{}'))])).encode())
class Tests(unittest.TestCase):
 def config(self):return dict(budget_cny=8,input_cny_per_million=1,output_cny_per_million=1,max_requests=10,max_input_tokens=2048,max_output_tokens=1024,max_seconds=60,
  bounded_response_recovery=True,recover_upstream_1210=True,allow_live=True,base_url='https://unit.invalid',api_key_env='MISSING_UNIT_TEST_KEY')
 def run_client(self,events,cfg=None):
  temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup);meter=runtime.MeteredClient(cfg or self.config(),temp.name);meter.verified_models.add('fixture')
  with patch.object(runtime.urllib.request,'urlopen',side_effect=events) as network,patch.object(runtime.time,'sleep',lambda *_:None):
   try:reply=meter.complete('fixture',dict(model='fixture',messages=[dict(role='user',content='unit')],max_tokens=1024));stopped=False
   except runtime.RunStop:reply=None;stopped=True
  return meter,network.call_count,reply,stopped
 def test_known_upstream_1210_recovers_once_and_keeps_unknown_reservation(self):
  meter,count,reply,stopped=self.run_client([error(),Response()]);self.assertFalse(stopped);self.assertEqual(reply,'{}');self.assertEqual(count,2)
  self.assertEqual(meter.calls[1]['status'],'reserved');self.assertEqual(meter.calls[2]['status'],'settled')
  self.assertGreater(meter.spent,meter.calls[2]['charge_cny'])
 def test_repeated_1210_stops_after_two_requests(self):
  meter,count,_,stopped=self.run_client([error(),error()]);self.assertTrue(stopped);self.assertEqual(count,2);self.assertEqual(len(meter.calls),2)
 def test_other_invalid_parameters_are_not_retried(self):
  for e in [error('1200'),error('1210','invalid_request_error')]:
   with self.subTest(error=e):
    _,count,_,stopped=self.run_client([e]);self.assertTrue(stopped);self.assertEqual(count,1)
 def test_request_cap_can_prevent_the_recovery(self):
  cfg=self.config();cfg['max_requests']=1;meter,count,_,stopped=self.run_client([error()],cfg)
  self.assertTrue(stopped);self.assertEqual(count,1);self.assertEqual(len(meter.calls),1)
if __name__=='__main__':unittest.main(verbosity=2)
