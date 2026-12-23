"""Exercise the actual official stream parser and ledger with offline sockets."""
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import official_client as api


def response(*frames, status=200):
    body = b''.join(b'data: '+(x if isinstance(x,bytes) else json.dumps(x).encode())+b'\n\n'
                    for x in frames) if status==200 else json.dumps(frames[0]).encode()
    resp = io.BytesIO(body)
    resp.status = status
    resp.getheader = lambda k: {'content-type':'text/event-stream', 'x-model-version':'v-test',
                                'x-ds-request-id':'ds-test'}.get(k.lower())
    return resp


def frame(delta, finish=None):
    return dict(id='chat1', model='deepseek-flash', system_fingerprint='test-fp',
                choices=[dict(index=0, delta=delta, finish_reason=finish)])


FIRST = frame(dict(tool_calls=[dict(index=0,id='call1',type='function',
                              function=dict(name='check',arguments='{"arg":'))]))
LAST = frame(dict(tool_calls=[dict(index=0,function=dict(arguments='3}'))]),'tool_calls')
USAGE = dict(usage=dict(prompt_tokens=20,completion_tokens=4,total_tokens=24,prompt_cache_hit_tokens=8),
             choices=[])
END = b'[DONE]'


class Client(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.journal = self.folder/'physical.jsonl'
        self.sent = []
        self.meta = dict(plan='abc', trial='trial1', role='solver', step=0,
                         physical=1, task='test', attempt=1, temperature=1.6, stream=False)
        self.msg = dict(messages=[dict(role='user',content='private prompt')],
                        tools=[dict(type='function',function=dict(name='check'))],max_tokens=16384)

    def invoke(self, resp):
        sock = SimpleNamespace(getpeername=lambda:(api.route.PIN,443), settimeout=lambda t:None)
        conn = SimpleNamespace(auto_open=False,sock=sock,request=lambda *a:self.sent.append(a),
                               close=lambda:None, getresponse=lambda:resp)
        proof = dict(peer=api.route.PIN,origins=[1,2],fallback=False)
        with patch.object(api.route,'connect',return_value=(conn,proof)), \
             patch.object(api,'held',return_value=False),patch.object(api,'token',return_value='private-key'), \
             patch.object(api,'peak',return_value=1):
            res, row = api.call(self.folder,self.meta,api.CFG,self.msg,time.monotonic()+60)
        self.assertEqual(len(self.sent),1)
        lines = self.journal.read_text(encoding='utf-8')
        self.assertNotIn('private',lines)
        a,b = [json.loads(s) for s in lines.splitlines()]
        self.assertEqual((a['event'],a['uid'],b['request_id']),('start',b['uid'],'ds-test'))
        self.assertEqual(b,row)
        return res,row

    def test_valid_tools(self):
        result,row = self.invoke(response(FIRST,LAST,USAGE,END))
        self.assertEqual(row['event'],'ok',row.get('error'))
        method,path,data,headers = self.sent[0]
        payload = json.loads(data)
        self.assertEqual((method,path,headers['Accept']),('POST','/v1/chat/completions','text/event-stream'))
        self.assertEqual((payload['model'],payload['temperature'],payload['max_tokens']),('deepseek-flash',1.6,16384))
        self.assertTrue(payload['stream'] and payload['stream_options']['include_usage'])
        self.assertEqual(payload['thinking'],{'type':'disabled'})
        self.assertEqual(result['calls'][0]['function']['arguments'],'{"arg":3}')
        self.assertEqual(row['toolnames'],['check'])
        self.assertEqual((row['returned'],row['version'],row['fingerprint']),('deepseek-flash','v-test','test-fp'))
        self.assertTrue(row['stream'] and row['done'])
        self.assertFalse(row['unknown'])
        self.assertEqual(row['tokens'],24)
        self.assertAlmostEqual(row['charge'],(12+4*4+8*.02)/1e6)

    def test_length_partial_tool_billed_never_delivered(self):
        u = dict(usage=dict(prompt_tokens=20,completion_tokens=16384,total_tokens=16404), choices=[])
        text = 'private content 中日文 русский ภาษาไทย '*18
        result,row = self.invoke(response(FIRST,frame(dict(content=text),'length'),u,END))
        self.assertIsNone(result)
        self.assertEqual((row['event'],row['error'],row['finish_reason']),('error','output_limit','length'))
        self.assertNotIn('toolnames',row)
        self.assertNotIn('reply_sha',row)
        self.assertTrue(row['done'] and row['output_stats']['mixed_scripts'])
        self.assertGreater(row['output_stats']['max_4gram_count'],1)
        self.assertFalse(row['unknown'])
        self.assertEqual(row['tokens'],16404)
        self.assertAlmostEqual(row['charge'],(20+16384*4)/1e6)

    def test_no_done_no_tool(self):
        result,row = self.invoke(response(FIRST,LAST,USAGE))
        self.assertIsNone(result)
        self.assertTrue(row['posted'] and row['unknown'])
        self.assertEqual(row['charge'],row['reserve'])
        self.assertNotIn('tokens',row)

    def test_terminal_invalid_tool_usage(self):
        result,row = self.invoke(response(FIRST,frame({},'tool_calls'),USAGE,END))
        self.assertIsNone(result)
        self.assertFalse(row['unknown'])
        self.assertEqual(row['tokens'],24)
        self.assertEqual(row['error'],'invalid_tool_json')
        self.assertNotIn('toolnames',row)

    def test_error_message_masked(self):
        result,row = self.invoke(response(dict(error=dict(message='invalid private-key')),status=400))
        self.assertIsNone(result)
        self.assertIn('HTTP 400 invalid',row['error'])
        self.assertTrue(row['unknown'])

    def test_aux_temperature_and_unknown_model(self):
        self.meta.update(role='semantic_planner',temperature=.3)
        wrong = dict(frame(dict(content='private'),'stop'),model='wrong')
        result,row = self.invoke(response(wrong,USAGE,END))
        self.assertIsNone(result)
        self.assertEqual(row['error'],'model mismatch')
        self.assertEqual(row['tokens'],24)
        self.assertEqual(json.loads(self.sent[0][2])['temperature'],.3)


if __name__=='__main__':
    unittest.main()
