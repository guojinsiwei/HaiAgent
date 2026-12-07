from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from hld_gui.learning import Evaluation, Usage
from hld_gui.registry import Registry
from hld_gui.schema import Bundle
from test_learning import approved_result


class RegistryTests(unittest.TestCase):
    def test_publication_is_explicit_and_pinned_episode_stays_on_old_version(self):
        with TemporaryDirectory() as tmp:
            registry = Registry(tmp)
            old = registry.initialize(Bundle())
            result = approved_result()
            self.assertEqual(registry.pin().identity, old.identity)
            new = registry.publish(result, expected_parent=old.identity)
            self.assertEqual(registry.pin().identity, result.candidate.identity)
            self.assertEqual(old.identity, Bundle().identity)
            self.assertNotEqual(old.identity, new.identity)
            self.assertEqual(len(list((Path(tmp)/'versions').glob('*.json'))), 2)
            self.assertEqual(len(list((Path(tmp)/'history').glob('*.json'))), 2)
            receipt = json.loads(next((Path(tmp)/'receipts').glob('*.json')).read_text())
            self.assertEqual(receipt['plan']['confirmation'], ['confirm1', 'confirm2'])
            self.assertEqual(receipt['candidate_id'], new.identity)
            with self.assertRaises(RuntimeError):
                registry.publish(result, expected_parent=old.identity)

    def test_unapproved_or_forged_stage_flags_do_not_publish(self):
        with TemporaryDirectory() as tmp:
            registry = Registry(tmp)
            parent = registry.initialize(Bundle())
            result = approved_result()
            for invalid in (replace(result, reason='rejected'), replace(result, stages=result.stages[:1]),
                            replace(result, proposal_usage=Usage(None, None))):
                with self.assertRaises(ValueError):
                    registry.publish(invalid, expected_parent=parent.identity)
            stage = result.stages[-1]
            trial = Evaluation('confirm1', result.candidate.identity, 0, Usage(70, 10))
            bad_stage = replace(stage, trials=(trial, *stage.trials[1:]), approved=True)
            invalid = replace(result, stages=(result.stages[0], bad_stage))
            with self.assertRaises(ValueError):
                registry.publish(invalid, expected_parent=parent.identity)
            self.assertEqual(registry.pin().identity, parent.identity)

    def test_historical_files_are_verified_and_cannot_be_overwritten(self):
        with TemporaryDirectory() as tmp:
            registry = Registry(tmp)
            parent = registry.initialize(Bundle())
            path = Path(tmp)/'versions'/(parent.identity+'.json')
            path.write_text('{"schema_version":1,"paradigms":[],"tampered":true}')
            with self.assertRaises(ValueError):
                registry.pin()
            with self.assertRaises(ValueError):
                registry._immutable('versions/'+parent.identity+'.json', parent.to_dict())

    def test_incomplete_activation_keeps_old_pointer_and_can_be_retried(self):
        with TemporaryDirectory() as tmp:
            registry = Registry(tmp)
            parent = registry.initialize(Bundle())
            result = approved_result()
            with patch.object(registry, '_activate', side_effect=OSError('disk')):
                with self.assertRaises(OSError):
                    registry.publish(result, expected_parent=parent.identity)
            self.assertEqual(registry.pin().identity, parent.identity)
            self.assertFalse((Path(tmp)/'publication.lock').exists())
            registry.publish(result, expected_parent=parent.identity)
            self.assertEqual(registry.pin().identity, result.candidate.identity)

    def test_existing_lock_and_malformed_active_path_fail_closed(self):
        with TemporaryDirectory() as tmp:
            registry = Registry(tmp)
            registry.initialize(Bundle())
            lock = Path(tmp)/'publication.lock'
            lock.write_text('{"pid":999999}')
            with self.assertRaises(RuntimeError):
                registry.publish(approved_result(), expected_parent=Bundle().identity)
            self.assertTrue(lock.exists())
            (Path(tmp)/'active.json').write_text('{"active":"../escape"}')
            with self.assertRaises(ValueError):
                registry.pin()


if __name__ == '__main__':
    unittest.main()
