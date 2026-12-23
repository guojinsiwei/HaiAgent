import json
from pathlib import Path
import tempfile
import unittest

from delta2_evo.deployment.recovery import retryable


class RetryTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.job=dict(experiment='e',task='test',arm='parent',id='id')
        self.work=self.root/'attempts/id/first'
        self.audit=self.work/'audit'
        self.audit.mkdir(parents=True)
        (self.work/'job.json').write_text(json.dumps(self.job))
        self.reason='gpt_response_id_changed'
        (self.audit/'provider-stop.json').write_text(json.dumps(dict(kind='protocol',reason=self.reason)))
        self.ledger=[dict(event='reserved'),dict(event='settled',usage={'input_tokens':10})]
        self.events=[dict(event='request'),dict(event='llm_identity'),
                     dict(event='response',code=self.reason,status=200,complete=False),
                     dict(event='settlement_accepted',tokens=10,usage={'input_tokens':10})]

    def check(self):
        for name,events in [('host-ledger',self.ledger),('provider-events',self.events)]:
            (self.audit/(name+'.jsonl')).write_text(
                ''.join(json.dumps(dict(self.job,lease='L',**e))+'\n' for e in events))
        return retryable(self.root,self.job)

    def test_one_retry_only(self):
        self.assertTrue(self.check())
        (self.work.parent/'second').mkdir()
        self.assertFalse(self.check())

    def test_no_release(self):
        self.events.append(dict(event='release'))
        self.assertFalse(self.check())

    def test_incomplete_or_mismatched_ledger(self):
        self.ledger[-1]['usage']['input_tokens']=9
        self.assertFalse(self.check())
        self.ledger.pop()
        self.assertFalse(self.check())

    def test_uncommitted_zero(self):
        (self.audit/'official.json').write_text('{"score":0}')
        self.assertFalse(self.check())

    def test_existing_result(self):
        (self.root/'results/id').mkdir(parents=True)
        self.assertFalse(self.check())

    def test_claim(self):
        (self.work.parent/'in-flight').mkdir()
        self.assertFalse(self.check())

    def test_other_failure(self):
        self.events[2]['code']='other'
        self.assertFalse(self.check())

    def test_no_second_layer_of_retries(self):
        for item in (dict(event='stream_retry'),dict(event='reconciliation_required'),
                     dict(event='provider_error',error_code='cyber_policy')):
            self.events.append(item)
            self.assertFalse(self.check())
            self.events.pop()
