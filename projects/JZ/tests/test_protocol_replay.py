"""Preserve good evidence, rerun invalid attempts, and respect inherited versions."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from additive.config import make_config
from additive.evolution import Registry
from additive.experiment import run_training_stream
from additive.replay import reusable_result
from test_additive_agent import FakeClient, FakeEnv, task, workspace_temp


class ProtocolReplayTests(unittest.TestCase):
    def setup_old(self, directory):
        cfg = make_config('baseline', design='solver_seed_v1')
        tasks = [task(i) for i in range(1, 4)]
        def clients(path, purpose):
            return FakeClient()
        clients.live = False
        def envs(spec):
            return FakeEnv()
        envs.live = False
        run_training_stream(cfg, tasks, directory, clients, envs)
        version = Registry(directory/'registry', cfg).current()
        for i, spec in enumerate(tasks, 1):
            (directory/('task-%04d'%i)/'execution.json').write_text(json.dumps(
                {'config': cfg, 'task': spec, 'version': version, 'source_sha256': 'old-source'}))
        manifest = {'schema_version': 1, 'root': str(directory.parent.resolve()),
                    'archive': str((directory.parent/'invalidated').resolve()), 'retained': {}}
        for i, spec in enumerate(tasks, 1):
            case = directory/('task-%04d'%i)
            manifest['retained'][spec['task_id']] = {
                'case': str(case.resolve()), 'result_file': 'episode/result.json',
                'sha256': {name: hashlib.sha256((case/name).read_bytes()).hexdigest() for name in
                           ['execution.json', 'episode/result.json', 'episode/trajectory.json']}}
        return cfg, tasks, version, manifest

    def test_reruns_only_removed_protocol_attempt_in_original_order(self):
        with workspace_temp() as td:
            directory = Path(td)/'train'
            cfg, tasks, version, manifest = self.setup_old(directory)
            archive = Path(td)/'invalidated'
            archive.mkdir()
            (directory/'registry').rename(archive/'registry')
            (directory/'task-0002').rename(archive/'task-0002')
            manifest['retained'].pop('2')
            calls = []
            def clients(path, purpose):
                calls.append(str(path))
                return FakeClient()
            clients.live = False
            def envs(spec):
                return FakeEnv()
            envs.live = False
            result = run_training_stream(cfg, tasks, directory, clients, envs,
                                         replay_manifest=manifest, concurrency=2)
            self.assertEqual([r['task_id'] for r in result['results']], ['1', '2', '3'])
            self.assertEqual(len(calls), 1)
            self.assertIn('task-0002', calls[0])
            self.assertEqual(result['results'][0]['runtime_source'], 'old-source')
            self.assertTrue((archive/'task-0002/episode/result.json').exists())

    def test_refuses_replay_without_archiving_derived_registry(self):
        with workspace_temp() as td:
            directory = Path(td)/'train'
            cfg, tasks, _, manifest = self.setup_old(directory)
            def clients(*a):
                raise AssertionError('model must not run')
            clients.live = False
            def envs(*a):
                raise AssertionError('GUI must not run')
            envs.live = False
            with self.assertRaisesRegex(ValueError, 'archive the old derived registry'):
                run_training_stream(cfg, tasks, directory, clients, envs, replay_manifest=manifest)

    def test_hash_mismatch_rejected_before_reusing_grade(self):
        with workspace_temp() as td:
            directory = Path(td)/'train'
            cfg, tasks, version, manifest = self.setup_old(directory)
            case = directory/'task-0001'
            with (case/'episode/result.json').open('a') as f:
                f.write(' ')
            with self.assertRaisesRegex(ValueError, 'evidence changed'):
                reusable_result(manifest, case, tasks[0], cfg, version)

    def test_changed_inherited_version_archives_old_attempt(self):
        with workspace_temp() as td:
            directory = Path(td)/'train'
            cfg, tasks, version, manifest = self.setup_old(directory)
            changed = copy.deepcopy(version)
            changed['task_experiences'] = [{'lesson': 'a changed inherited version'}]
            case = directory/'task-0001'
            self.assertIsNone(reusable_result(manifest, case, tasks[0], cfg, changed))
            self.assertFalse(case.exists())
            self.assertTrue((Path(manifest['archive'])/'changed-inherited-version/task-0001/episode/result.json').exists())


if __name__ == '__main__':
    unittest.main()
