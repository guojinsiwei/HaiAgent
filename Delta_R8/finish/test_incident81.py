"""Self-contained fixtures. Never dispatch or touch live experiment files."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

if __package__:
    from . import incident81 as incident
else:
    import incident81 as incident


class IncidentTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.put('HOLD', dict(reason='repeated engineering failures', errors={
            'gpt_stream_missing_final_receipt': 3, 'gpt_stream_idle_timeout': 1}))
        cases = [dict(task=str(n//2), slot=['control','fixed'][n%2], policy=n) for n in range(16)]
        self.put('campaign.json', {})
        self.tag = incident._digest([{},'validation81',cases])
        self.put('validation81-cases.json', dict(tag=self.tag,cases=cases))
        lock = dict(jobs=incident._digest(cases),assignment={})
        self.folders, receipts, waiting = [], {}, []
        for i,c in enumerate(cases):
            k = incident._digest([c['task'],c['policy']])[:20]
            lock['assignment'].setdefault(c['task'],{})[c['slot']] = k
            d = Path('runs')/k
            self.folders.append(self.root/d)
            if i >= 11:
                waiting.append(k)
                continue
            self.put(d/'source.json',dict(campaign=self.tag,case=c))
            exp = incident._digest([self.tag,c['task'],c['policy']])
            z = dict(c,status='error',experiment=exp,requests=0,settled=0,physical=0,reason='ValueError')
            raw = None
            if i < 9:
                z.update(requests=2,settled=1,physical=80,reason='gpt_stream_idle_timeout')
                events = [dict(event='request',lease='ok'),
                          dict(event='settlement_accepted',lease='ok',tokens=80),
                          dict(event='request',role='solver',request_hash='hash'),
                          dict(event='response',complete=False,usage_state='missing',
                               code=z['reason'],elapsed_ms=360000),
                          dict(event='reconciliation_required',output_delivered=False,reason=z['reason'])]
                raw = b'\n'.join(json.dumps(dict(dict(task=c['task'],experiment=exp,lease=str(i)),
                                                **e)).encode() for e in events)
                f = self.root/d/'child/audit/provider-events.jsonl'
                f.parent.mkdir(parents=True)
                f.write_bytes(raw)
            else:
                (self.root/d/'failure.log').write_text('ValueError: paid entry held\n')
            self.put(d/'outcome.json',z)
            receipts[k] = [incident._digest(z),incident.sha256(raw).hexdigest() if raw else None]
        self.put('validation81-lock.json',lock)
        self.put('progress.json',dict(phase='validation81',status='held',active=[],waiting=waiting,
                                     counts=dict(error=11), passes=0,experiment=self.tag))
        pins = patch.multiple(incident,TAG=self.tag,LOCK=incident._digest(lock),
                              RECEIPTS=incident._digest(receipts))
        pins.start()
        self.addCleanup(pins.stop)

    def put(self,name,data):
        p = self.root/name
        p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(data))

    def test_read_only_manifest(self):
        def snapshot():
            return {p:p.read_bytes() for p in self.root.rglob('*') if p.is_file()}
        before = snapshot()
        out = json.loads(json.dumps(incident.inspect_old(self.root)))
        self.assertEqual(snapshot(),before)
        self.assertEqual([out['old_tag'],out['unsettled'],out['old_physical']],[self.tag,9,720])
        self.assertEqual([len(out[n]) for n in ('failed','blocked','waiting')],[9,2,5])
        self.assertTrue(all(r['request_id'] is None for r in out['failed'].values()))

    def test_protect_score_zero(self):
        self.put(self.folders[0]/'child/audit/official.json',dict(score=0))
        with self.assertRaisesRegex(ValueError,'ungraded'):
            incident.inspect_old(self.root)

    def test_reject_delivered(self):
        f = self.folders[0]/'child/audit/provider-events.jsonl'
        f.write_bytes(f.read_bytes().replace(b'"output_delivered": false',b'"output_delivered": true'))
        with self.assertRaisesRegex(ValueError,'ledger'):
            incident.inspect_old(self.root)

    def test_no_operator_override(self):
        self.put('USER-STOP', {})
        with self.assertRaisesRegex(ValueError,'operator stop'):
            incident.inspect_old(self.root)

    def test_drain_required(self):
        self.put('progress.json',dict(phase='validation81',status='draining'))
        with self.assertRaisesRegex(ValueError,'not drained'):
            incident.inspect_old(self.root)


if __name__ == '__main__':
    unittest.main()
