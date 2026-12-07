"""Explicit upstream quota rejection: bounded same-input retry, no GUI replay."""
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
import urllib.error
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'yz_source'))
from python.runtime import MeteredClient,ProviderRateLimited,TransientTransport,RunStop
from python.request_gate import health


class RateQuotaTests(unittest.TestCase):
    def config(self):
        return dict(allow_live=True,base_url='https://example.invalid/v1',budget_cny=10,
                    input_cny_per_million=.25,output_cny_per_million=.8,max_input_tokens=1000,
                    max_output_tokens=100,max_requests=10,transport_recoveries=0,rate_limit_recoveries=2)

    def test_exact_quota_rejection_classified(self):
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(self.config(),d);c.verified_models.add('fixture')
            def failure(*a,**kw):
                raise urllib.error.HTTPError('https://example.invalid',400,'quota',{},
                    io.BytesIO(b'{"error":{"code":"Throttling.RateQuota","type":"Throttling"}}'))
            with patch('python.runtime.urllib.request.urlopen',failure),patch('python.provider_pause.current_key',return_value=''):
                with self.assertRaises(ProviderRateLimited):c._network_send({'model':'fixture'})

    def test_two_rejections_then_success_preserves_payload_and_reservations(self):
        seen=[]
        def send(payload):
            seen.append(json.loads(json.dumps(payload)))
            if len(seen)<3:raise ProviderRateLimited('quota')
            return {'usage':{'prompt_tokens':20,'completion_tokens':3},
                    'choices':[{'finish_reason':'stop','message':{'content':'{}'}}]}
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(self.config(),d,sender=send)
            self.assertEqual(c.complete('solver',{'model':'fixture','messages':[]}), '{}')
            self.assertEqual(len(c.calls),3);self.assertEqual(seen,[seen[0]]*3)
            self.assertEqual([x['status'] for x in c.calls.values()],['reserved','reserved','settled'])

    def test_rate_retry_is_bounded(self):
        def send(payload):raise ProviderRateLimited('quota')
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(self.config(),d,sender=send)
            with self.assertRaises(RunStop):c.complete('solver',{'model':'fixture','messages':[]})
            self.assertEqual(len(c.calls),3)

    def test_ambiguous_network_failure_not_replayed(self):
        def send(payload):raise TransientTransport('unknown')
        with tempfile.TemporaryDirectory() as d:
            c=MeteredClient(self.config(),d,sender=send)
            with self.assertRaises(RunStop):c.complete('solver',{'model':'fixture','messages':[]})
            self.assertEqual(len(c.calls),1)

    def test_inflight_success_does_not_clear_quota_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'health.json';p.write_text('{}');cfg={'transport_gate_directory':d}
            health(cfg,False,'ProviderRateLimited');first=json.loads(p.read_text())
            health(cfg,True);second=json.loads(p.read_text())
            self.assertEqual(first['rate_limit_until'],second['rate_limit_until'])
            self.assertEqual(second['adaptive_interval'],10)


if __name__=='__main__':unittest.main()
