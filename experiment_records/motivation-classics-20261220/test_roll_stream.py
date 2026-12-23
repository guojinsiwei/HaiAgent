import io
import json
import time
import unittest
from unittest.mock import patch
import roll_stream as s


class Reply(io.BytesIO):
    def getheader(self, _):
        return 'text/event-stream; charset=utf-8'


def feed(*parts):
    return Reply(b':keepalive\r\n\r\n'+b''.join(b'data: '+(v if isinstance(v,bytes) else json.dumps(v).encode())+b'\r\n\r\n' for v in parts))


ONE=dict(id='a',model='m',system_fingerprint='fp',choices=[dict(delta=dict(reasoning_content='hidden',content='he'))])
TWO=dict(id='a',model='m',choices=[dict(delta=dict(content='llo'),finish_reason='stop')])
U=dict(usage=dict(prompt_tokens=4,completion_tokens=2,total_tokens=6))
END=b'[DONE]'


class TestTransport(unittest.TestCase):
    def setUp(self):
        self.row=dict(price_window=1,role='solver')
    def receive(self,*parts):
        return s.receive(feed(*parts),self.row,time.monotonic())
    def validate(self,text):
        return s.validate(self.row,text,dict(account_reasoning=True),
               dict(model='m',max_tokens=16384,messages=[dict(content='{"requirement_catalog":[]}')]),(.39,1.56,.0078))
    def test_usage_tail_and_fingerprint(self):
        v=self.validate(self.receive(ONE,TWO,U,END))
        self.assertEqual(v['content'],'hello')
        self.assertEqual(self.row['tokens'],6)
        self.assertTrue(self.row['done'])
        self.assertEqual(self.row['fingerprint'],'fp')
        self.assertNotIn('hidden',str(self.row))
    def test_eof_with_usage(self):
        with self.assertRaisesRegex(ValueError,'EOF'):self.receive(ONE,TWO,U)
    def test_no_usage(self):
        with self.assertRaisesRegex(ValueError,'missing usage'):self.validate(self.receive(ONE,TWO,END))
    def test_bad_usage(self):
        with self.assertRaisesRegex(ValueError,'invalid usage'):
            self.validate(self.receive(ONE,TWO,dict(usage=dict(U['usage'],total_tokens=4)),END))
    def test_malformed_frame(self):
        with self.assertRaises(ValueError):self.receive(ONE,b'{"x":bad}',U,END)
    def test_drift(self):
        with self.assertRaisesRegex(ValueError,'model mismatch'):self.receive(ONE,dict(TWO,model='other'),U,END)
    def test_error_in_200(self):
        with self.assertRaisesRegex(ValueError,'upstream busy'):self.receive(ONE,dict(error=dict(message='upstream busy')),END)
    def test_unfinished(self):
        with self.assertRaisesRegex(ValueError,'not completed'):self.validate(self.receive(ONE,U,END))
        self.assertGreater(self.row['charge'],0)
    def test_invalid_plan_before_forward(self):
        self.row['role']='critic'
        with patch.object(s,'critic_check',return_value={'ok':False,'error':'invalid JSON'}):
            with self.assertRaisesRegex(ValueError,'critic invalid'):self.validate(self.receive(ONE,TWO,U,END))
        self.assertEqual(self.row['tokens'],6)


if __name__=='__main__':unittest.main()
