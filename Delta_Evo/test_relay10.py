"""The optional deployment test runs the real guard with a fake host connection."""
import contextlib
import datetime
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

import relay10 as relay


def fixture(directory,job,prompt,number,remaining):
    usage=dict(input_tokens=5,output_tokens=2,cache_read_input_tokens=3,cache_creation_input_tokens=0)
    n=2 if prompt=='retry' else 1
    leases=[str(i) for i in range(n)]
    with (directory/'host-ledger.jsonl').open('w') as out:
        for i,lease in enumerate(leases,1):
            print(json.dumps(dict(event='settled',peer=relay.PEER,lease=lease,usage=usage,
                                  spent=job['prefix_spent']+54*i)),file=out)
    return dict(text=prompt+'!',audit=dict(ok=True,experiment=job['experiment'],task=job['task'],
        arm='evolution',requests=n,unsettled=[],leases=leases,
        versions=[dict(returned=relay.MODEL,role='workflow_generator')]))


class LedgerTest(unittest.TestCase):
    def setUp(self):
        ctx=contextlib.ExitStack()
        self.addCleanup(ctx.close)
        self.root=Path(ctx.enter_context(tempfile.TemporaryDirectory()))
        if sys.platform=='win32':
            ctx.enter_context(patch.dict(sys.modules,{'fcntl':Mock()}))
        self.live=ctx.enter_context(patch.object(relay,'_live',side_effect=fixture))
        self.ask=relay.Relay(self.root,'test',3)

    def test_retry_spend_restart_and_cached_reuse(self):
        self.assertEqual(self.ask('retry'),'retry!')
        self.assertEqual(relay.Relay(self.root,'test',3).generate('retry'),'retry!')
        self.assertEqual(self.ask('test2'),'test2!')
        self.assertEqual(self.live.call_count,2)
        self.assertEqual(self.live.call_args.args[1]['prefix_spent'],108)
        self.assertEqual(self.live.call_args.args[-1],1)
        with self.assertRaises(RuntimeError): self.ask('test3')
        with self.assertRaises(RuntimeError): relay.Relay(self.root,'test',4)('test3')
        self.assertEqual(self.live.call_count,2)

    def test_unsettled_fails_closed(self):
        self.live.side_effect=TimeoutError()
        with self.assertRaises(TimeoutError): self.ask('first')
        with self.assertRaisesRegex(RuntimeError,'pending'): self.ask('first')
        with self.assertRaisesRegex(RuntimeError,'pending'): self.ask('second')
        self.assertEqual(self.live.call_count,1)

    def test_route_drift(self):
        gate=Mock(PEER=relay.PEER,ENDPOINT=relay.ENDPOINT,MODEL=relay.MODEL)
        good=dict(peer=relay.PEER,endpoint=relay.ENDPOINT,fallback=False,
                  origins=[dict(city='London',country='GB')]*2)
        gate.verify.return_value=good
        self.assertEqual(relay._route(gate),good)
        for field,value in [('peer','other'),('fallback',True),('origins',[])]:
            gate.verify.return_value=dict(good,**{field:value})
            with self.assertRaisesRegex(RuntimeError,'route'): relay._route(gate)

    def test_bad_meter(self):
        self.ask('test')
        p=self.root/'proposal-001'/'host-ledger.jsonl'
        rec=json.loads(p.read_bytes())
        p.write_text(json.dumps(dict(rec,spent=1)))
        with self.assertRaisesRegex(RuntimeError,'discrepancy'):self.ask('second')
        self.assertEqual(self.live.call_count,1)


@unittest.skipUnless((Path(__file__).resolve().parent/'finish'/'stream81.py').exists()
                     and sys.platform.startswith('linux'),'requires staged Unix gate')
class DeploymentTest(unittest.TestCase):
    def test_guard_without_api(self):
        import engine
        import stream81
        from test_stream81 import FakeConnection
        gate=engine.gate
        stream81.install()
        ingress=dict(peer=relay.PEER,endpoint=relay.ENDPOINT,host=gate.HOST,fallback=False,
                     utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),tls='TLSv1.3',http_head=405,
                     origins=[dict(source=x,city='London',country='GB') for x in (
                         f'https://ipinfo.io/{relay.PEER}/json', f'https://ipwho.is/{relay.PEER}')])
        # stream81 binds each dial's read/write methods to the current Unix
        # handler. Reusing the first socket after it closes corrupts the repair.
        fakes=[FakeConnection('ok') for _ in range(2)]
        with tempfile.TemporaryDirectory(dir=engine.ROOT) as tmp:
            d=Path(tmp)
            cred=d/'.config/hld-benchmark-credentials'
            cred.mkdir(parents=True)
            (cred/'relaycore-gpt-ab40.key').write_text('fixture-only-ab40')
            with patch.object(gate,'verify',return_value=ingress),patch.object(stream81,'CONNECT',side_effect=fakes),\
                 patch.object(gate,'dial',side_effect=AssertionError('no network permitted')),patch.object(Path,'home',return_value=d):
                ask=relay.Relay(d/'audit','test',2)
                self.assertEqual(ask('offline'),'test')
                self.assertEqual(ask('offline'),'test')
                self.assertEqual(ask('repair'),'test')
                self.assertEqual([c.count for c in fakes],[1,1])
                self.assertEqual(relay._read(d/'audit/proposal-002/request.json')['prefix_spent'],45)

if __name__=='__main__':
    unittest.main()
