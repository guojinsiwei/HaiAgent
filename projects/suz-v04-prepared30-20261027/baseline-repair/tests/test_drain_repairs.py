import copy,json,sys,tempfile,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from adapters.asm_reproduction import AnchorBank,SchemaError
from adapters.transport import Session
from infra.runtime import MeteredClient,RunStop

def anchor(content,step,links=(),**extra):
 return dict(type='context_info',content=content,evidence=[dict(step=step,observation=content)],
  links=[dict(target=i,relation='depends_on',reason='observed prerequisite') for i in links],**extra)
def config(**extra):
 return dict(budget_cny=8,input_cny_per_million=1,output_cny_per_million=1,max_requests=20,
  max_input_tokens=10000,max_output_tokens=1024,truncation_recovery_tokens=1024,
  bounded_response_recovery=True,output_recovery_reasoning_effort='low',solver_model='glm-test',**extra)

class DrainRepairTests(unittest.TestCase):
 def bank(self):
  bank=AnchorBank();bank.observe(1,b'frame1')
  bank=bank.updated(dict(anchors=[anchor('old condition',1)],invalidate=[]),{1},1,set())
  bank.observe(2,b'frame2');return bank
 def test_explicit_new_alias_can_reestablish_dependency_after_replacement(self):
  bank=self.bank();old=copy.deepcopy(bank.anchors)
  value=dict(anchors=[anchor('new condition',2,replaces='a00001',local_id='N1'),
   anchor('newly observed consequence',2,['N1'],local_id='N2')],invalidate=[])
  new=bank.updated(value,{2},2,{'a00001'})
  self.assertEqual(bank.anchors,old)
  self.assertFalse(new.anchors['a00001']['active'])
  self.assertEqual(new.anchors['a00003']['links'][0]['target'],'a00002')
  self.assertEqual([x['id'] for x in new.retrieve(['a00003'])],['a00002','a00003'])
 def test_retired_versions_are_not_automatically_rebound(self):
  bank=self.bank();old=copy.deepcopy(bank.anchors)
  with self.assertRaisesRegex(SchemaError,'retired version'):
   bank.updated(dict(anchors=[anchor('new condition',2,replaces='a00001',local_id='N1'),
    anchor('unsupported old consequence',2,['a00001'])],invalidate=[]),{2},2,{'a00001'})
  self.assertEqual(old,bank.anchors)
 def test_forward_self_duplicate_and_unknown_aliases_are_rejected(self):
  for rows in ([anchor('forward',2,['N2']),anchor('later',2,local_id='N2')],
    [anchor('self',2,['N1'],local_id='N1')],
    [anchor('first',2,local_id='N1'),anchor('duplicate',2,local_id='N1')],
    [anchor('missing',2,['N9'])]):
   bank=self.bank()
   with self.assertRaises(SchemaError):bank.updated(dict(anchors=rows,invalidate=[]),{2},2,{'a00001'})
 def test_auxiliary_requests_use_initial_cap_and_leave_recovery_headroom(self):
  class Fake:
   calls={}
   def complete(self,role,payload):self.payload=payload;return '{}'
  with tempfile.TemporaryDirectory() as tmp:
   fake=Fake();session=Session(fake,config(initial_output_tokens=512),tmp);session.call('aux',[])
   self.assertEqual(fake.payload['max_tokens'],512)
 def test_same_cap_truncation_recovery_is_metered_and_bounded(self):
  for failures in (1,2):
   payloads=[]
   def sender(payload):
    payloads.append(copy.deepcopy(payload))
    return dict(usage=dict(prompt_tokens=100,completion_tokens=20),choices=[dict(
     finish_reason='length' if len(payloads)<=failures else 'stop',message=dict(content='{}'))])
   with tempfile.TemporaryDirectory() as tmp:
    meter=MeteredClient(config(),tmp,sender=sender)
    if failures==1:self.assertEqual(meter.complete('aux',dict(messages=[],max_tokens=1024)),'{}')
    else:
     with self.assertRaises(RunStop):meter.complete('aux',dict(messages=[],max_tokens=1024))
    self.assertEqual(len(payloads),2);self.assertEqual(len(meter.calls),2)
    self.assertTrue(all(x['status']=='settled' for x in meter.calls.values()))
    self.assertEqual(payloads[1]['max_tokens'],1024);self.assertEqual(payloads[1]['reasoning_effort'],'low')
 def test_same_cap_retry_still_obeys_request_limit(self):
  def sender(payload):return dict(usage=dict(prompt_tokens=100,completion_tokens=20),choices=[dict(finish_reason='length',message=dict(content='{}'))])
  with tempfile.TemporaryDirectory() as tmp:
   cfg=config();cfg['max_requests']=1;meter=MeteredClient(cfg,tmp,sender=sender)
   with self.assertRaisesRegex(RunStop,'request limit'):meter.complete('aux',dict(messages=[],max_tokens=1024))
   self.assertEqual(len(meter.calls),1)

if __name__=='__main__':unittest.main()
