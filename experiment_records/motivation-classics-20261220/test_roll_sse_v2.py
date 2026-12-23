from unittest import TestCase
import time
from test_roll_stream import feed, ONE,TWO,U,END
from roll_sse_v2 import receive,original_validate

def frame(id, delta=None, finish=None, **kwargs):
    return dict(id=id,model='m',choices=[dict(index=0,delta=delta or {},finish_reason=finish)],**kwargs)

BEGIN=frame('gate',dict(role='assistant',content=''))
PAYLOAD=frame('a',dict(content='hello'),finish='stop')

class Frames(TestCase):
    def setUp(self):
        self.row=dict(role='solver',price_window=1)
    def answer(self,*parts):
        text=receive(feed(*parts),self.row,time.monotonic())
        return original_validate(self.row,text,dict(account_reasoning=True),
               dict(model='m',max_tokens=16384),(.39,1.56,.0078))
    def test_alias_before_data(self):
        result=self.answer(BEGIN,ONE,TWO,U,END)
        self.assertEqual(result['content'],'hello')
        self.assertEqual(self.row['empty_prefix_id'],'gate')
        self.assertEqual(self.row['completion_id'],'a')
        self.assertTrue(self.row['done'])
        self.assertNotIn('hidden',str(self.row))
    def test_mixed(self):
        with self.assertRaisesRegex(ValueError,'ID drift'):
            self.answer(ONE,dict(TWO,id='mismatch'),U,END)
    def test_trace_is_payload(self):
        with self.assertRaisesRegex(ValueError,'ID drift'):
            self.answer(frame('b',dict(reasoning_content='secret')),PAYLOAD,U,END)
    def test_repeat_drift(self):
        with self.assertRaisesRegex(ValueError,'ID drift'):
            self.answer(BEGIN,frame('second'),PAYLOAD,U,END)
    def test_error_has_priority(self):
        with self.assertRaisesRegex(ValueError,'provider: invalid params'):
            self.answer(ONE,dict(id='other',error=dict(message='invalid params')),END)
    def test_no_usage_fails(self):
        with self.assertRaisesRegex(ValueError,'missing usage'):
            self.answer(BEGIN,PAYLOAD,END)
    def test_empty(self):
        with self.assertRaisesRegex(ValueError,'upstream empty'):
            self.answer(BEGIN,frame('other',finish='stop'),END)
    def test_model_drift(self):
        with self.assertRaisesRegex(ValueError,'model mismatch'):
            self.answer(BEGIN,dict(PAYLOAD,model='other'),U,END)
    def test_invalid_usage(self):
        with self.assertRaisesRegex(ValueError,'contradictory usage'):
            self.answer(BEGIN,PAYLOAD,U,dict(usage=dict(U['usage'],prompt_tokens=5)),END)
    def test_version_drift(self):
        with self.assertRaisesRegex(ValueError,'inconsistent version'):
            self.answer(dict(BEGIN,model_version='a'),dict(PAYLOAD,model_version='b'),U,END)
    def test_eof_before_done(self):
        with self.assertRaisesRegex(ValueError,'EOF'):
            self.answer(BEGIN,PAYLOAD,U)
    def test_trace_mirrored_as_text(self):
        with self.assertRaisesRegex(ValueError,'mirrored reasoning without usage'):
            self.answer(frame('a',dict(reasoning_content='hello')),PAYLOAD,END)
        self.assertNotIn('hello',str(self.row))
    def test_paid_mirror_never_reaches_solver(self):
        with self.assertRaisesRegex(ValueError,'not completed'):
            self.answer(frame('a',dict(reasoning_content='hello')),PAYLOAD,U,END)
        self.assertEqual(self.row['tokens'],6)
    def test_equal_length_different_content(self):
        r=self.answer(frame('a',dict(reasoning_content='other')),PAYLOAD,U,END)
        self.assertEqual(r['content'],'hello')
