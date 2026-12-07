from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import deploy_online as deploy

TEST_ROOT = Path(__file__).resolve().parent / '.test-tmp'
TEST_ROOT.mkdir(exist_ok=True)


class DeploymentTests(unittest.TestCase):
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


if __name__ == '__main__':
    unittest.main()
