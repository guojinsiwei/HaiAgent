import io
import json
import time
import unittest

import sse_merge as s


class Response(io.BytesIO):
    status = 200
    def getheader(self, name):
        return {'content-type':'text/event-stream; charset=utf-8',
                'x-model-version':'v1'}.get(name)


def frame(delta, finish=None):
    return dict(id='completion', model='m', choices=[dict(index=0, delta=delta, finish_reason=finish)])


def tool(i, name=None, args=None, uid=None):
    return dict(index=i, id=uid, type='function', function=dict(name=name, arguments=args))


def feed(*frames):
    return Response(b':heartbeat\r\n\r\n' + b''.join(b'data: ' +
                    (x if isinstance(x, bytes) else json.dumps(x).encode()) + b'\r\n\r\n'
                    for x in frames))


U = dict(usage=dict(prompt_tokens=12, completion_tokens=4, total_tokens=16), choices=[])
END = b'[DONE]'
TEXT = frame(dict(content='ok'), 'stop')
FIRST = frame(dict(tool_calls=[tool(0, 're', '{"a":', 'x'), tool(1, 'bash', '{', 'y')]))
LAST = frame(dict(tool_calls=[tool(1, args='}'), tool(0, 'ad', '3}')]), 'tool_calls')


class TestMerge(unittest.TestCase):
    def setUp(self):
        self.row = {}

    def parse(self, *x):
        return s.receive(feed(*x), self.row, time.monotonic(), time.monotonic() + 60)

    def test_parallel_tools(self):
        x = self.parse(FIRST, LAST, U, END)
        calls = x['choices'][0]['message']['tool_calls']
        self.assertEqual([c['id'] for c in calls], ['x', 'y'])
        self.assertEqual(calls[0]['function'], dict(name='read', arguments='{"a":3}'))
        self.assertEqual(calls[1]['function'], dict(name='bash', arguments='{}'))
        self.assertNotIn('index', calls[0])
        self.assertEqual(x['usage'], U['usage'])
        self.assertTrue(self.row['done'])

    def test_trace_and_model(self):
        t = dict(frame(dict(reasoning_content='hidden',content='你')), snapshot='s1',
                 system_fingerprint='fp', temperature=1.2)
        x = self.parse(t, TEXT, U, END)
        self.assertEqual(x['choices'][0]['message']['content'], '你ok')
        self.assertEqual(x['choices'][0]['message']['reasoning_content'], 'hidden')
        self.assertNotIn('hidden', str(self.row))
        self.assertEqual((x['system_fingerprint'],x['snapshot'],x['temperature'],x['model_version']),
                         ('fp','s1',1.2,'v1'))

    def test_json(self):
        x = dict(U, model='m', id='a', choices=[dict(message=dict(content=None, tool_calls=[
            dict(type='function', id='q', function=dict(name='check',arguments='{}'))]),
            finish_reason='tool_calls')])
        r = Response(json.dumps(x).encode())
        r.getheader = lambda k:'application/json' if k == 'content-type' else None
        y = s.receive(r,self.row,time.monotonic(),None)
        self.assertEqual(y['choices'][0]['message']['tool_calls'], x['choices'][0]['message']['tool_calls'])
        self.assertEqual(self.row['mode'],'json')

    def test_http_error(self):
        r = Response(b'{"error":{"message":"invalid parameter"}}')
        r.status = 400
        self.assertEqual(s.receive(r,self.row,time.monotonic(),None)['error']['message'], 'invalid parameter')

    def test_partial(self):
        for frames in ((FIRST,LAST,U),(FIRST,END),(TEXT,END),(FIRST,U,END),
                       (TEXT,TEXT,U,END),
                       (TEXT,dict(model='changed'),U,END),(TEXT,b'bad json',U,END),
                       (frame(dict(tool_calls=[tool(1,'foo','{}','abc')]),'tool_calls'),U,END),
                       (FIRST,frame(dict(tool_calls=[tool(0,'foo','{}','abc')]),'tool_calls'),U,END)):
            with self.subTest(frames=frames), self.assertRaises(ValueError):
                self.setUp()
                self.parse(*frames)

    def test_cut_tool_stays_inert(self):
        x=self.parse(FIRST,frame({},'length'),U,END)
        self.assertEqual(x['usage']['total_tokens'],16)
        self.assertEqual(x['choices'][0]['finish_reason'],'length')
        self.assertNotIn('tool_calls',x['choices'][0]['message'])

    def test_bad_args_no_partial(self):
        x=self.parse(FIRST,frame({},'tool_calls'),U,END)
        self.assertIn('tool_json_error',self.row)
        self.assertNotIn('tool_calls',x['choices'][0]['message'])
        self.assertTrue(self.row['done'])
        self.assertEqual(x['usage'],U['usage'])
    def test_sse_error(self):
        with self.assertRaisesRegex(ValueError, 'upstream failed'):
            self.parse(FIRST,dict(error=dict(message='upstream failed')),END)
        self.assertEqual(self.row['returned'],'m')

    def test_expired(self):
        with self.assertRaises(TimeoutError):
            s.receive(feed(TEXT,U,END),self.row,time.monotonic(),time.monotonic()-1)


if __name__ == '__main__':
    unittest.main()
