import io,json,pathlib,sys,time,unittest,tempfile
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parent))
from transport_response import read_response,ResponseFormatError

def chunk(content='',finish=None,usage=None):
    d=dict(choices=[dict(index=0,delta=dict(content=content),finish_reason=finish)])
    if usage is not None:d['usage']=usage
    return d
USAGE=dict(prompt_tokens=12,completion_tokens=3,total_tokens=15)
def event(d):return 'data: '+json.dumps(d)+'\n\n'
class Tests(unittest.TestCase):
 def decode(self,s):return read_response(io.BytesIO(s.encode()),time.monotonic()+5)
 def test_json_response_is_supported_even_when_stream_requested(self):
  d=dict(choices=[dict(finish_reason='stop',message=dict(content='ok'))],usage=USAGE)
  self.assertEqual(self.decode(json.dumps(d)),d)
 def test_done_without_final_blank_line_is_complete(self):
  s=event(chunk('ok','stop',USAGE))+'data: [DONE]'
  self.assertEqual(self.decode(s)['choices'][0]['message']['content'],'ok')
 def test_final_usage_event_without_blank_line_is_processed(self):
  s=event(chunk('ok','stop'))+'data: '+json.dumps(dict(choices=[],usage=USAGE))
  self.assertEqual(self.decode(s)['usage'],USAGE)
 def test_clean_eof_after_authoritative_finish_and_usage_is_complete(self):
  self.assertEqual(self.decode(event(chunk('ok','stop',USAGE)))['usage'],USAGE)
 def test_comments_bom_and_crlf_do_not_corrupt_stream(self):
  s='\ufeff: keepalive\r\n\r\n'+event(chunk('ok','stop',USAGE)).replace('\n','\r\n')+'data: [DONE]\r\n\r\n'
  self.assertEqual(self.decode(s)['choices'][0]['message']['content'],'ok')
 def test_partial_usage_does_not_replace_complete_authoritative_usage(self):
  s=event(chunk('ok','stop',USAGE))+event(dict(choices=[],usage=dict(prompt_tokens=None)))+'data: [DONE]\n\n'
  self.assertEqual(self.decode(s)['usage'],USAGE)
 def test_split_multiline_json_event_is_joined(self):
  s='data: {"choices": [{"index":0,"delta":{"content":"ok"},\ndata: "finish_reason":"stop"}], "usage":'+json.dumps(USAGE)+'}\n\ndata: [DONE]\n\n'
  self.assertEqual(self.decode(s)['choices'][0]['message']['content'],'ok')
 def test_missing_usage_cannot_be_promoted_to_success(self):
  with self.assertRaises(ResponseFormatError):self.decode(event(chunk('ok','stop'))+'data: [DONE]\n\n')
 def test_missing_finish_cannot_be_promoted_to_success(self):
  with self.assertRaises(ResponseFormatError):self.decode(event(chunk('ok',None,USAGE))+'data: [DONE]\n\n')
 def test_malformed_json_retains_failure_and_records_only_redacted_metadata(self):
  with tempfile.TemporaryDirectory(dir=pathlib.Path(__file__).resolve().parent) as tmp:
   path=pathlib.Path(tmp)/'trace.jsonl'
   with self.assertRaises(ResponseFormatError):read_response(io.BytesIO(b'data: {broken\n\n'),time.monotonic()+5,path,secret='fixture-secret')
   text=path.read_text();self.assertNotIn('fixture-secret',text);self.assertNotIn('{broken',text);self.assertFalse(json.loads(text)['credential_recorded'])
 def test_length_finish_is_preserved_for_metered_output_recovery(self):
  self.assertEqual(self.decode(event(chunk('partial','length',USAGE)))['choices'][0]['finish_reason'],'length')
if __name__=='__main__':unittest.main(verbosity=2)
