from pathlib import Path
import hashlib
import os
import tempfile
import unittest
from unittest.mock import patch

import deploy_online as deploy

TEST_ROOT = Path(__file__).resolve().parent / '.test-tmp'
TEST_ROOT.mkdir(exist_ok=True)


class DeploymentTests(unittest.TestCase):
    def test_manifest_pins_distinct_sources_and_rejects_unconfined_paths(self):
        expected = {'files': {'lib/new.mjs': 'c' * 64}}
        result = deploy.validate_spec('a' * 64, 'b' * 64, expected)
        self.assertEqual(result['files'], expected['files'])
        for path in ('../secret.py', '/root/file.py', 'C:/secret.py', 'lib\\secret.py', 'lib//secret.py',
                     'lib/./secret.py', 'config.json'):
            with self.assertRaisesRegex(ValueError, 'confined'):
                deploy.validate_spec('a' * 64, 'b' * 64, {'files': {path: 'c' * 64}})
        with self.assertRaisesRegex(ValueError, 'distinct'):
            deploy.validate_spec('a' * 64, 'a' * 64, expected)

    def test_source_diff_includes_additions_and_modifications(self):
        old = {'files': [{'path': 'same', 'sha256': 's'}, {'path': 'changed', 'sha256': 'a'}]}
        new = {'files': [{'path': 'same', 'sha256': 's'}, {'path': 'changed', 'sha256': 'b'},
                         {'path': 'added', 'sha256': 'c'}]}
        self.assertEqual(deploy.changed_files(old, new), {'changed', 'added'})

    def test_launch_preserves_three_arms_cadence_and_shared_budget(self):
        root = Path('/experiment')
        with patch.object(deploy.subprocess, 'Popen') as popen:
            deploy.launch_stream(root, {'python': '/python'},
                                 {'full': 20, 'without_local': 20, 'without_task': 30}, 'log')
        command = popen.call_args.args[0]
        self.assertEqual(command[:4], ['/python', str(deploy.WRAPPER), '/python', '-u'])
        self.assertEqual(command[-6:], ['--eight-after', '20', '20', '30', '--budget-limit-cny', '1000'])
        self.assertNotIn('without_collaboration', command)

    def test_pending_respects_eight_task_commit_and_completed_summary(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            root = Path(directory)
            for arm in deploy.ARMS:
                armroot = root / 'arms' / arm
                (armroot / 'updates' / '36').mkdir(parents=True)
                (armroot / 'updates' / '44').mkdir()
                deploy.save(armroot / 'status.json', {'status': 'running', 'updates': [
                    {'after_episode': 10}, {'after_episode': 20}, {'after_episode': 28}, {'after_episode': 36}]})
            self.assertEqual(len(deploy.pending(root, {})), 3)
            deploy.save(root / 'arms' / 'full' / 'updates' / '44' / 'summary.json', {'published': False})
            self.assertEqual(len(deploy.pending(root, {})), 2)

    def test_parent_thread_learning_is_not_safe_to_pause(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            work = Path(directory)
            self.assertFalse(deploy.pending_ready([work], [], b'/runtime/evaluate.mjs'))
            (work / 'background.json').write_text('{}')
            command = [b'node', b'/runtime/evaluate.mjs', os.fsencode(work / 'background.json')]
            self.assertTrue(deploy.pending_ready([work], [command], b'/runtime/evaluate.mjs'))
            (work / 'evaluation-result.json').write_text('{}')
            self.assertTrue(deploy.pending_ready([work], [], b'/runtime/evaluate.mjs'))

    def test_lane_batch_waits_for_top_level_commit_instead_of_partial_recovery(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            work = Path(directory)
            (work / 'evaluations' / 'workflow').mkdir(parents=True)
            (work / 'evaluation-result.json').write_text('{}')
            (work / 'evaluations' / 'workflow' / 'evaluation-result.json').write_text('{}')
            self.assertFalse(deploy.pending_ready([work], [], b'/runtime/evaluate.mjs'))
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            work = Path(directory)
            (work / 'learning' / 'task').mkdir(parents=True)
            self.assertFalse(deploy.pending_ready([work], [], b'/runtime/evaluate.mjs'))

    def test_preparation_checks_actual_patch_bytes_and_preserves_current_runtime(self):
        with tempfile.TemporaryDirectory(dir=TEST_ROOT) as directory:
            root = Path(directory) / 'online'
            reviewed = Path(directory) / 'reviewed'
            staged = root / 'stage'
            (root / 'runtime').mkdir(parents=True)
            reviewed.mkdir()
            (root / 'runtime' / 'same.py').write_text('old')
            data = b'new reviewed content\n'
            (reviewed / 'same.py').write_bytes(data)
            file_hash = hashlib.sha256(data).hexdigest()
            old = {'sha256': 'a' * 64, 'files': [{'path': 'same.py', 'sha256': 'c' * 64}]}
            new = {'sha256': 'b' * 64, 'files': [{'path': 'same.py', 'sha256': file_hash}]}
            spec = deploy.validate_spec('a' * 64, 'b' * 64, {'files': {'same.py': file_hash}})
            with patch.object(deploy, 'cli', side_effect=[old, new, new]):
                deploy.prepare(root, reviewed, staged, {'node': 'node', 'runtime_sha256': 'a' * 64}, spec)
            self.assertEqual((root / 'runtime' / 'same.py').read_text(), 'old')
            self.assertEqual((staged / 'same.py').read_bytes(), data)
            (reviewed / 'same.py').write_text('unreviewed replacement')
            with patch.object(deploy, 'cli', side_effect=[old, new]):
                with self.assertRaisesRegex(ValueError, 'file differs'):
                    deploy.prepare(root, reviewed, staged, {'node': 'node', 'runtime_sha256': 'a' * 64}, spec)


if __name__ == '__main__':
    unittest.main()
