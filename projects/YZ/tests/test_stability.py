"""Zero-paid fault injection: real child pipes, RPC, usage and reservation recovery."""
import io,json,queue,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from python.curl_transport import CurlResponse,TransportError
from python.runtime import ControllerBridge,MeteredClient,RunStop,TransientTransport
from python.runtime_policy import stability_profile,seconds


def config(**kw):
    return dict(dict(task_id='offline',allow_live=False,budget_cny=8,
        input_cny_per_million=.8,output_cny_per_million=2.8,max_requests=100,
        max_input_tokens=1000,max_output_tokens=100),**kw)


def response(tokens=20):
    return dict(choices=[dict(finish_reason='stop',message=dict(content='safe answer'))],
        usage=dict(prompt_tokens=100,completion_tokens=tokens,
                   completion_tokens_details=dict(reasoning_tokens=max(0,tokens-10))))


class PipeTests(unittest.TestCase):
    def run_pipe(self,script,**limits):
        script="import sys;sys.stdout.reconfigure(newline='\\n');"+script
        p=subprocess.Popen([sys.executable,'-u','-c',script],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        r=CurlResponse(p,None,**limits)
        self.addCleanup(lambda:[s.close() for s in [p.stdin,p.stdout,p.stderr]])
        self.addCleanup(r.close)
        return r

    def test_delayed_first_response_completes_with_generous_first_wait(self):
        r=self.run_pipe("import time;time.sleep(.3);print('HTTP/2 200\\r\\nContent-Type: text/plain\\r\\n\\r\\nanswer',flush=True)",first_response=2,idle=.1,total=3)
        self.assertEqual(r.headers_ready().read(),b'answer\n')

    def test_continuous_stream_outlives_idle_interval(self):
        r=self.run_pipe("import time;print('HTTP/2 200\\r\\n\\r\\n',flush=True);\nfor i in range(8):\n print('data: heartbeat',flush=True);time.sleep(.1)",first_response=2,idle=.4,total=4)
        self.assertEqual(r.headers_ready().read().count(b'heartbeat'),8)

    def test_no_headers_has_distinct_first_response_deadline(self):
        r=self.run_pipe('import time;time.sleep(3)',first_response=.2,total=4)
        with self.assertRaises(TransportError) as e:r.headers_ready()
        self.assertEqual(e.exception.detail['category'],'first_response_timeout')

    def test_headers_without_body_still_use_first_response_deadline(self):
        r=self.run_pipe("import time;print('HTTP/2 200\\r\\n',flush=True);time.sleep(3)",first_response=.5,total=4)
        with self.assertRaises(TransportError) as e:r.headers_ready().read()
        self.assertEqual(e.exception.detail['category'],'first_response_timeout')

    def test_stream_idle_and_total_deadlines_are_distinct(self):
        r=self.run_pipe("import time;print('HTTP/2 200\\r\\n\\r\\ndata: hello',flush=True);time.sleep(3)",first_response=2,idle=.2,total=4)
        with self.assertRaises(TransportError) as e:r.headers_ready().read()
        self.assertEqual(e.exception.detail['category'],'stream_idle_timeout')
        r=self.run_pipe("import time;print('HTTP/2 200\\r\\n\\r\\n',flush=True);\nfor i in range(30):\n print('heartbeat',flush=True);time.sleep(.05)",first_response=2,idle=.3,total=.5)
        with self.assertRaises(TransportError) as e:r.headers_ready().read()
        self.assertEqual(e.exception.detail['category'],'total_timeout')

    def test_curl_exit_and_stderr_are_not_swallowed_or_leaked(self):
        r=self.run_pipe("import sys;sys.stderr.write('curl: (28) timeout SECRET https://user:REDACTED_USE_ENV@host '+('x'*200000));sys.exit(28)",total=4)
        with self.assertRaises(TransportError) as e:r.headers_ready()
        self.assertEqual(e.exception.detail['curl_code'],28)
        self.assertIn(28,e.exception.detail['stderr_codes'])
        self.assertNotIn('SECRET',str(e.exception));self.assertNotIn('pass@',str(e.exception))


class RecoveryTests(unittest.TestCase):
    def test_above_requested_within_reserved_bound_is_preserved_and_usable(self):
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(config(max_billable_output_tokens=500),d,sender=lambda _:response(350))
            self.assertEqual(c.complete('solver',{}),'safe answer')
            self.assertAlmostEqual(c.spent,(100*.8+350*2.8)/1e6)
            self.assertEqual(c.calls[1]['reserved_output_tokens'],500)
            self.assertIn('usage_above_requested_within_reservation',(Path(d)/'transport-events.jsonl').read_text())

    def test_above_reserved_or_missing_usage_archives_answer_and_stops(self):
        for usage in [dict(prompt_tokens=100,completion_tokens=501),{}]:
            with self.subTest(usage=usage),tempfile.TemporaryDirectory() as d:
                c=MeteredClient(config(max_billable_output_tokens=500),d,sender=lambda _:{**response(),'usage':usage})
                with self.assertRaises(RunStop):c.complete('critic',{})
                saved=json.loads((Path(d)/'model-responses.jsonl').read_text())
                self.assertEqual(saved['choices'][0]['message']['content'],'safe answer')
                self.assertEqual(len(c.calls),1)
                self.assertEqual(c.calls[1]['status'],'settled' if usage else 'reserved')

    def test_known_unsent_releases_unknown_retains_and_identity_links_retries(self):
        for acceptance in ['not_sent','unknown']:
            with self.subTest(acceptance=acceptance),tempfile.TemporaryDirectory() as d:
                count=0
                def send(_):
                    nonlocal count
                    count+=1
                    if count<3:raise TransientTransport('injected',acceptance)
                    return response()
                c=MeteredClient(config(bounded_response_recovery=True,transport_recoveries=3),d,sender=send)
                self.assertEqual(c.complete('solver',{}),'safe answer')
                self.assertEqual(len(c.calls),3)
                self.assertEqual(len({r['logical_request_id'] for r in c.calls.values()}),1)
                self.assertEqual(c.calls[1]['status'],'not_sent' if acceptance=='not_sent' else 'reserved')
                self.assertEqual([r['attempt'] for r in c.calls.values()],[1,2,3])

    def test_retries_still_stop_at_budget_without_another_send(self):
        with tempfile.TemporaryDirectory() as d:
            calls=[]
            def send(_):calls.append(1);raise TransientTransport('unknown')
            c=MeteredClient(config(budget_cny=.0012,bounded_response_recovery=True,transport_recoveries=3),d,sender=send)
            with self.assertRaisesRegex(RunStop,'budget'):c.complete('solver',{})
            self.assertEqual(len(calls),1)

    def test_phase_details_survive_runtime_wrapper(self):
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(config(allow_live=True,base_url='http://127.0.0.1:1/v1',completion_transport='curl_http2'),d)
            c.verified_models.add('offline')
            with patch('python.curl_transport.open_completion',side_effect=TransportError('stream_idle_timeout','stream',28,123)):
                with self.assertRaisesRegex(TransientTransport,'stream_idle_timeout'):c._network_send({'model':'offline'})
            events=[json.loads(x) for x in (Path(d)/'transport-events.jsonl').read_text().splitlines()]
            self.assertEqual(events[-1]['detail']['received_bytes'],123)


class ControllerTests(unittest.TestCase):
    def test_real_handshake_then_init_and_stable_ids(self):
        with tempfile.TemporaryDirectory() as d:
            b=ControllerBridge(d,'offline','inspect screen',{})
            try:self.assertIn('step',b.call('snapshot'))
            finally:b.close()
            events=[json.loads(x) for x in (Path(d)/'controller-events.jsonl').read_text().splitlines()]
            self.assertEqual([r['op'] for r in events],['ping','init','snapshot'])
            self.assertEqual([r['request_id'] for r in events],[1,2,3])

    def test_one_failed_readiness_restarts_before_initialization(self):
        original=ControllerBridge.call;attempts=[]
        def call(bridge,op,**kw):
            if op=='ping':
                attempts.append(bridge.process.pid)
                if len(attempts)==1:raise RunStop('injected startup failure')
            return original(bridge,op,**kw)
        with tempfile.TemporaryDirectory() as d,patch.object(ControllerBridge,'call',call):
            b=ControllerBridge(d,'offline','inspect screen',{})
            b.close()
            self.assertEqual(len(set(attempts)),2)
            self.assertTrue((Path(d)/'controller.json').exists())

    def fake(self,line=None):
        b=object.__new__(ControllerBridge)
        b.process=SimpleNamespace(stdin=io.StringIO(),poll=lambda:None)
        b.messages=queue.Queue();b.rpc_timeout=.02;b.strict_ids=True
        if line is not None:b.messages.put(json.dumps(line))
        return b

    def test_timeout_poisoned_bridge_cannot_consume_late_response_or_replay(self):
        b=self.fake()
        with self.assertRaisesRegex(RunStop,'rpc_timeout'):b.call('apply',role='planner',value={})
        b.messages.put(json.dumps(dict(ok=True,request_id=1,result={})))
        with self.assertRaisesRegex(RunStop,'reconciliation'):b.call('halt')
        self.assertEqual(len(b.process.stdin.getvalue().splitlines()),1)

    def test_wrong_response_id_is_terminal(self):
        b=self.fake(dict(ok=True,request_id=99,result={}))
        with self.assertRaisesRegex(RunStop,'ID mismatch'):b.call('snapshot')
        self.assertTrue(b.poisoned)


class PolicyTests(unittest.TestCase):
    def test_staged_candidate_enables_controls_and_raises_waits_without_changing_budget(self):
        from scripts.stage_critic_release import stage
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'runtime.json'
            cfg=config(solver_model='glm-5.3-flash',role_model='glm-5.3-flash',
                request_timeout=480,shared_budget=dict(total_limit_cny=800,bucket_limit_cny=8))
            source.write_text(json.dumps(cfg))
            stage(root/'candidate',source,stability=True)
            out=json.loads((root/'candidate/model-config.json').read_text())
            for name in ['hld_controls','route_execution','structured_context','hld_critic','adaptive_recovery']:
                self.assertTrue(out[name])
            self.assertEqual(out['request_timeout'],7200)
            self.assertEqual(out['shared_budget'],cfg['shared_budget'])
            self.assertEqual(out['budget_cny'],8)
            self.assertEqual(json.loads(source.read_text()),cfg)

    def test_high_limits_and_financial_policy_preserved(self):
        original=config(solver_model='glm-5.3-flash',role_model='glm-5.3-flash',request_timeout=480,
            max_steps=9007199254740991,max_seconds=9007199254740991,
            shared_budget=dict(total_limit_cny=800,bucket_limit_cny=8))
        cfg=stability_profile(original)
        for key in ['max_steps','max_seconds','max_requests','budget_cny','shared_budget','solver_model','role_model']:
            self.assertEqual(cfg[key],original[key])
        self.assertEqual(cfg['request_timeout'],7200);self.assertEqual(cfg['max_billable_output_tokens'],131072)
        self.assertEqual(stability_profile({**original,'request_timeout':10000})['request_timeout'],10000)
        for invalid in [0,-1,True,float('inf')]:
            with self.assertRaises(ValueError):seconds({'request_timeout':invalid},'request_timeout')

    def test_gate_preparation_is_independent_and_excess_workers_drain(self):
        from scripts.prepare_stability_gates import prepare,audit
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)/'gates';cfg=prepare(root)
            self.assertNotEqual(cfg['transport_gate_directory'],cfg['controller_gate_directory'])
            self.assertEqual(len(list((root/'controller').glob('slot-*.lock'))),32)
            with self.assertRaises(FileExistsError):prepare(root)
        report=audit(26,30,12,4)
        self.assertTrue(report['draining']);self.assertEqual(report['new_environment_slots'],0)
        self.assertFalse(report['kill_existing'])
