import ast,unittest,re,math,types,copy
from pathlib import Path
p=Path(__file__).with_name('zh_pair_maintenance.py');tree=ast.parse(p.read_text(encoding='utf8'))
names={'http_transport_code','verify_http_terminal_receipts','terminal_reason'}
ns={'re':re,'math':math,'lane_path':lambda s:Path('/registered')/s,'require':lambda ok,why:None if ok else (_ for _ in ()).throw(ValueError(why)),
 '_zh_web':types.SimpleNamespace(LANE='B/webarena_verified',timeout_reason=lambda e:False),'_zero_init':types.SimpleNamespace(DOCKER_CREATE_TIMEOUT='docker_timeout'),
 '_zh_frame':types.SimpleNamespace(FRAME_READ_ERROR='frame_error')}
for n in tree.body:
 if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id in ['HTTP_TRANSPORT_STOP','TRANSPORT_STOP','NATIVE_STOP_PREFIXES','LIMIT_REASON','ROLE_RECEIPT_REASON','RETRIEVAL_RECEIPT_REASON'] for x in n.targets):exec(compile(ast.Module([n],type_ignores=[]),str(p),'exec'),ns)
for n in tree.body:
 if isinstance(n,ast.FunctionDef) and n.name in names:exec(compile(ast.Module([n],type_ignores=[]),str(p),'exec'),ns)
reason='model transport failed; charge remains reserved: HTTP 502; bounded recovery exhausted or disabled'
class Checks(unittest.TestCase):
 def args(self):
  return ['502',{25:{'status':'reserved'}},{24:{'status':'settled'},25:{'status':'reserved'}},[{'call_id':25,'phase':'completion_start','time':1},{'call_id':25,'phase':'response_headers','time':2,'error_type':'HTTP/2:502'}],[{'id':24}]]
 def reject(self,a):
  with self.assertRaises(ValueError):ns['verify_http_terminal_receipts'](*a)
 def test_lane_scope(self):
  for lane in ['A/osworld_verified','A/webarena_verified','B/webarena_verified']:
   self.assertIsNone(ns['terminal_reason']('RuntimeError: native_protocol_or_engineering_stop: '+reason,ns['lane_path'](lane)))
  self.assertEqual(ns['terminal_reason']('RuntimeError: native_protocol_or_engineering_stop: '+reason,ns['lane_path']('B/osworld_verified')),reason)
 def test_allowed_codes_only(self):
  for code in ['400','401','402','403','404','429','500','502extra','999']:
   self.assertIsNone(ns['http_transport_code'](reason.replace('502',code),ns['lane_path']('B/osworld_verified')))
  for code in ['502','503','504']:self.assertEqual(ns['http_transport_code'](reason.replace('502',code),ns['lane_path']('B/osworld_verified')),code)
 def test_complete_proof_is_read_only(self):
  a=self.args();before=copy.deepcopy(a);ns['verify_http_terminal_receipts'](*a);self.assertEqual(a,before)
 def test_status_must_agree(self):
  for code in ['200','503','500']:
   a=self.args();a[3][1]['error_type']='HTTP/2:'+code;self.reject(a)
 def test_call_id_must_agree(self):
  a=self.args();a[3][1]['call_id']=24;self.reject(a)
 def test_missing_start_or_header(self):
  for idx in [0,1]:
   a=self.args();a[3].pop(idx);self.reject(a)
 def test_multiple_headers_rejected(self):
  a=self.args();a[3].append(a[3][1].copy());self.reject(a)
 def test_earlier_reservation_rejected(self):
  a=self.args();a[1]={23:{'status':'reserved'}};self.reject(a)
 def test_multiple_unknowns_rejected(self):
  a=self.args();a[1][24]={'status':'reserved'};self.reject(a)
 def test_response_must_be_absent(self):
  a=self.args();a[4].append({'id':25});self.reject(a)
 def test_usage_must_be_absent(self):
  a=self.args();a[1][25]['usage']={'prompt_tokens':1};self.reject(a)
 def test_time_order(self):
  for v in [0,float('inf'),float('nan'),'2']:
   a=self.args();a[3][1]['time']=v;self.reject(a)
 def test_original_class_error_supported(self):
  s=reason.replace('HTTP 502','StreamProviderError');self.assertEqual(ns['terminal_reason']('RuntimeError: native_protocol_or_engineering_stop: '+s,ns['lane_path']('B/osworld_verified')),s)
 def test_unknown_text_denied(self):
  for s in ['HTTP 502','RuntimeError: '+reason,reason+' extra','FAIL']:
   self.assertIsNone(ns['terminal_reason'](s,ns['lane_path']('B/osworld_verified')))
if __name__=='__main__':unittest.main(verbosity=2)
