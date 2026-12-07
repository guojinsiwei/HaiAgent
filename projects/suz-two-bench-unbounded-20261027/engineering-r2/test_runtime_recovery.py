import io,json,pathlib,sys,tempfile,unittest
from unittest.mock import patch
F=pathlib.Path('/data/share/lizh639/gui-methods-transport-r2-20261027/opencua-r1');sys.path.insert(0,str(F))
from infra import runtime
class Response(io.BytesIO):
 def __init__(self,text,ctype='text/event-stream'):super().__init__(text.encode());self.headers={'Content-Type':ctype}
def good():return json.dumps(dict(usage=dict(prompt_tokens=10,completion_tokens=5),choices=[dict(finish_reason='stop',message=dict(content='ok'))]))
class Tests(unittest.TestCase):
 def run_client(self,responses):
  tmp=tempfile.TemporaryDirectory();self.addCleanup(tmp.cleanup)
  cfg=dict(budget_cny=8,input_cny_per_million=.8,output_cny_per_million=2.8,max_requests=100,max_seconds=100,max_input_tokens=2048,max_output_tokens=1024,initial_output_tokens=512,bounded_response_recovery=True,allow_live=True,base_url='https://fixture.invalid',stream_responses=True)
  c=runtime.MeteredClient(cfg,tmp.name);c.verified_models.add('fixture');events=iter(responses);sent=[]
  def send(req,**kwargs):sent.append(json.loads(req.data));return next(events)
  with patch.object(runtime.urllib.request,'urlopen',side_effect=send),patch.object(runtime.time,'sleep',lambda _:None):
   try:value=c.complete('solver',dict(model='fixture',messages=[],max_tokens=512));stop=False
   except runtime.RunStop:value=None;stop=True
  return c,sent,value,stop,pathlib.Path(tmp.name)
 def test_one_nonstream_recovery_retains_unknown_charge_and_uses_same_messages(self):
  c,sent,value,stop,path=self.run_client([Response('data: {broken\n\n'),Response(good(),'application/json')])
  self.assertFalse(stop);self.assertEqual(value,'ok');self.assertEqual([x['stream'] for x in sent],[True,False]);self.assertEqual(sent[0]['messages'],sent[1]['messages'])
  self.assertEqual(c.calls[1]['status'],'reserved');self.assertEqual(c.calls[2]['status'],'settled');self.assertTrue((path/'transport-observations.jsonl').exists())
 def test_two_invalid_responses_stop_without_unknown_usage_refund(self):
  c,sent,_,stop,_=self.run_client([Response('data: {broken\n\n'),Response('{broken','application/json')])
  self.assertTrue(stop);self.assertEqual(len(sent),2);self.assertEqual(len(c.calls),2);self.assertTrue(all(x['status']=='reserved' for x in c.calls.values()))
 def test_json_body_with_stream_content_type_does_not_need_a_paid_retry(self):
  c,sent,value,stop,_=self.run_client([Response(good())]);self.assertFalse(stop);self.assertEqual(value,'ok');self.assertEqual(len(sent),1);self.assertEqual(c.calls[1]['status'],'settled')
 def test_missing_token_usage_is_never_used_as_an_executable_response(self):
  bad='data: '+json.dumps(dict(choices=[dict(index=0,delta=dict(content='do action'),finish_reason='stop')]))+'\n\ndata: [DONE]\n\n'
  c,sent,value,stop,_=self.run_client([Response(bad),Response(bad)])
  self.assertTrue(stop);self.assertIsNone(value);self.assertEqual(len(sent),2);self.assertTrue(all(x['status']=='reserved' for x in c.calls.values()))
if __name__=='__main__':unittest.main(verbosity=2)
