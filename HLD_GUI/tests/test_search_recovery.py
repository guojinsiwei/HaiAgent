from dataclasses import asdict
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'experiments'))
from train_osworld import run, digest, source_digest, write
from test_campaign import plan_fixture
from hld_gui import Bundle, Evaluation, Feedback, Gate, Proposal, Usage, learn
from hld_gui.schema import Paradigm, Step, validate_dependencies


class SearchRecoveryTests(unittest.TestCase):
    def test_monitor_can_skip_planner_and_must_be_rejected_before_gui(self):
        unsafe = Bundle((Paradigm('unsafe', 'step', (
            Step('monitor'), Step('planner', when={'route_blocked': True}),
            Step('solver', inputs=('plan',), fresh=('plan',))), when={'route_blocked': True}),))
        with self.assertRaisesRegex(ValueError, 'conditional path'):
            validate_dependencies(unsafe)
        safe = Bundle((Paradigm('safe', 'step', (
            Step('monitor'), Step('planner'),
            Step('solver', inputs=('plan',), fresh=('plan',)))),))
        validate_dependencies(safe)

    def test_recovery_preserves_protocol_claims_and_archives_terminal_result(self):
        with TemporaryDirectory() as temp:
            study, _ = plan_fixture(Path(temp))
            p = study.protocol
            def fail(state):
                raise RuntimeError('engineering failure')
            result = learn(Bundle(), [Feedback(t,{}) for t in ['train','selection']],
                p['splits']['development'], p['splits']['confirmation'], fail, Mock(),
                gate=Gate(min_cases=2), heldout_ids=p['splits']['test'],
                task_groups=p['groups'], study=study)
            # Only known search failures are admitted.
            with study._transaction() as (_, state):
                state['learning_result']['reason'] = 'proposal_error:SearchError'
            before = study.identity
            study.recover_search('f'*64, {'cleanup_verified':True, 'reason':'known fixture'})
            self.assertEqual(study.identity, before)
            self.assertEqual(study.source_sha256, 'f'*64)
            self.assertEqual(study.snapshot()['phase'], 'recovery_ready')
            self.assertEqual(len(study.snapshot()['recoveries']), 1)
            with self.assertRaises(ValueError):
                study.recover_search('f'*64, {'cleanup_verified':True})


if __name__ == '__main__': unittest.main()
