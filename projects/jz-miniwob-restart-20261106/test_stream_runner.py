import copy
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import stream_runner as runner

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_bytes())


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding='utf-8')


class RunStop(BaseException):
    pass


class StreamTests(unittest.TestCase):
    def fixture(self, root, *, failure=None, resume_prefix=0):
        arm = 'without_collaboration' if resume_prefix else 'full'
        armroot = root / 'arms' / arm
        initial = {'registry_version_id': 'base', 'config': {'version_id': 'base', 'experiences': []}}
        save(armroot / 'initial.json', initial)
        manifest = {'tasks': [{'id': str(i)} for i in range(1, 301)],
                    'checkpoints': [{'after_episode': i} for i in range(10, 300, 10)]}
        executed, learned = [], []
        active = [initial]
        if resume_prefix:
            save(armroot / 'status.json', {'arm': arm, 'results': [
                {'index': i, 'task_id': str(i), 'version': 'base', 'official_score': 1}
                for i in range(1, resume_prefix+1)], 'updates': []})

        def episode(root, plan, arm, job, current, out):
            executed.append(int(out.name))
            return {'official_score': 0}

        def evolve(root, plan, manifest, arm, checkpoint, current, sources):
            end = checkpoint['after_episode']
            learned.append(end)
            if failure:
                failure(end)
            prior = max((c['after_episode'] for c in manifest['checkpoints'] if c['after_episode'] < end), default=0)
            self.assertEqual([int(p.parent.name) for p in sources], list(range(prior+1, end+1)))
            self.assertTrue(set(range(11 if resume_prefix else 1, end+1)) <= set(executed))
            return {'before_version': 'base', 'after_version': 'base', 'published': False,
                    'workflow_changed': False}

        native = types.SimpleNamespace(read=read, save=save,
            cli=lambda *args: copy.deepcopy(active[0]), episode=episode, evolve=evolve,
            check_stop=lambda root: None)
        return arm, manifest, native, executed, learned

    def test_fresh_arm_scores_300_with_29_batch_barriers(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            arm, manifest, native, executed, learned = self.fixture(root)
            with patch.dict(sys.modules, {'python.runtime': types.SimpleNamespace(RunStop=RunStop)}):
                result = runner.run_arm(native, root, {}, manifest, arm)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(sorted(executed), list(range(1, 301)))
            self.assertEqual(learned, list(range(10, 300, 10)))
            self.assertEqual(list((root / 'arms').iterdir()), [root / 'arms' / arm])

    def test_resume_keeps_scored_prefix_and_recovers_completed_summary(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            arm, manifest, native, executed, learned = self.fixture(root, resume_prefix=10)
            save(root / 'arms' / arm / 'updates/10/summary.json', {
                'before_version': 'base', 'after_version': 'base', 'published': False,
                'workflow_changed': False})
            with patch.dict(sys.modules, {'python.runtime': types.SimpleNamespace(RunStop=RunStop)}):
                result = runner.run_arm(native, root, {}, manifest, arm, resume=True)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(sorted(executed), list(range(11, 301)))
            self.assertEqual(learned, list(range(20, 300, 10)))
            state = read(root / 'arms' / arm / 'status.json')
            self.assertEqual(sum(r['official_score'] for r in state['results']), 10)
            self.assertEqual(len(state['updates']), 29)

    def test_only_evidence_insufficiency_continues_learning_integrity_error_stops(self):
        for error, expected in [(ValueError('source has no supplied accepted event'), 'completed'),
                                (ValueError('batch source hash/task mismatch'), 'stopped'),
                                (RunStop('budget limit reached'), 'stopped')]:
            with self.subTest(error=str(error)), tempfile.TemporaryDirectory(dir=ROOT) as tmp:
                def fail(end):
                    if end == 10:
                        raise error
                root = Path(tmp)
                arm, manifest, native, executed, learned = self.fixture(root, failure=fail)
                with patch.dict(sys.modules, {'python.runtime': types.SimpleNamespace(RunStop=RunStop)}):
                    result = runner.run_arm(native, root, {}, manifest, arm)
                self.assertEqual(result['status'], expected)
                if expected == 'stopped':
                    self.assertEqual(sorted(executed), list(range(1, 11)))

    def test_switch_after_in_flight_batch_keeps_scores_and_uses_eight_frozen_sources(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            arm, manifest, native, executed, learned = self.fixture(root, resume_prefix=10)
            for task in manifest['tasks']:
                task['domain'] = ('form', 'search')[int(task['id']) % 2]
            manifest['evolution_plan'] = {'min_distinct_training_tasks': 10, 'min_domains': 3}
            for checkpoint in manifest['checkpoints']:
                end = checkpoint['after_episode']
                for key in ('local_sources', 'task_validation'):
                    checkpoint[key] = [{'id': f'{key}-{end}', 'name': key, 'seed': end}]
            schedule = runner.eight_task_schedule(manifest, 20)
            original_evolve = native.evolve

            def check_threshold(root, plan, manifest, arm, checkpoint, current, sources):
                if checkpoint['after_episode'] > 20:
                    self.assertEqual(manifest['evolution_plan'], {'min_distinct_training_tasks': 8, 'min_domains': 2})
                return original_evolve(root, plan, manifest, arm, checkpoint, current, sources)

            native.evolve = check_threshold
            save(root / 'arms' / arm / 'updates/10/summary.json', {
                'before_version': 'base', 'after_version': 'base', 'published': False,
                'workflow_changed': False})
            with patch.dict(sys.modules, {'python.runtime': types.SimpleNamespace(RunStop=RunStop)}):
                result = runner.run_arm(native, root, {}, schedule, arm, resume=True)
            self.assertEqual(result['status'], 'completed')
            self.assertEqual(sorted(executed), list(range(11, 301)))
            self.assertEqual(learned, [20, *range(28, 300, 8)])

    def test_adoption_accepts_100_and_300_only_with_exact_task_config(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            current = {'config': {'version_id': 'base'}}
            out = root / 'episode'
            plan = {'shared_budget': {'path': 'existing.sqlite', 'bucket': 'ablation',
                                     'total_limit_cny': 300, 'bucket_limit_cny': 300}}
            def base(root, plan, arm, current, task, live):
                return {'task_id': task, 'shared_budget': plan['shared_budget'],
                        'collaboration_evolution': current, 'online_ablation_arm': arm,
                        'transport_recoveries': 0}
            native = types.SimpleNamespace(read=read, save=save, original_base_config=base)
            save(out / 'result.json', {'official_score': 1})
            save(out / 'batch-source.json', {'taskId': 'task', 'collaborationEvolution': current['config'],
                'halted': 'done', 'events': [{'type': 'halt', 'reason': 'done'}]})
            for ceiling in (100, 300):
                historical_plan = copy.deepcopy(plan)
                historical_plan['shared_budget'].update(total_limit_cny=ceiling, bucket_limit_cny=ceiling)
                cfg = base(root, historical_plan, 'without_collaboration', current['config'], 'task', True)
                cfg.update(transport_recoveries=1, bounded_response_recovery=True)
                save(out / 'run-config.json', cfg)
                result = runner.adopt_episode(native, root, plan, 'without_collaboration', {'id': 'task'}, current, out)
                self.assertEqual(result['official_score'], 1)
            cfg['shared_budget']['path'] = 'different.sqlite'
            save(out / 'run-config.json', cfg)
            with self.assertRaisesRegex(ValueError, 'configuration differs'):
                runner.adopt_episode(native, root, plan, 'without_collaboration', {'id': 'task'}, current, out)

    def test_accounting_preserves_existing_calls_and_reservations(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            ledger = Path(tmp) / 'budget.sqlite'
            with closing(sqlite3.connect(ledger)) as db:
                db.execute('CREATE TABLE limits(name TEXT,amount REAL)')
                db.executemany('INSERT INTO limits VALUES (?,?)', [('total', 300), ('bucket:ablation', 300)])
                db.execute('CREATE TABLE calls(status TEXT, charge REAL)')
                db.executemany('INSERT INTO calls VALUES (?,?)', [('settled', 33.93), ('reserved', 25.67)])
                db.commit()
            before = ledger.read_bytes()
            value = runner.accounting({'path': str(ledger), 'bucket': 'ablation'})
            self.assertEqual(dict((r[0], r[2]) for r in value), {'settled': 33.93, 'reserved': 25.67})
            self.assertEqual(ledger.read_bytes(), before)

    def test_engineering_failure_zero_score_stops_without_scoring_or_learning(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            root = Path(tmp)
            arm, manifest, native, executed, learned = self.fixture(root)

            def failed_episode(root, plan, arm, job, current, out):
                executed.append(job['id'])
                result = {'official_score': 0, 'outcome_kind': 'engineering_failure',
                          'status': 'model transport failed'}
                save(out / 'result.json', result)
                return result

            native.episode = failed_episode
            with patch.dict(sys.modules, {'python.runtime': types.SimpleNamespace(RunStop=RunStop)}):
                result = runner.run_arm(native, root, {}, manifest, arm)
            self.assertEqual(result['status'], 'stopped')
            self.assertEqual(result['completed'], 0)
            self.assertEqual(learned, [])
            self.assertLessEqual(len(executed), 2)
            self.assertIn('engineering_failure', read(root / 'arms' / arm / 'stream-error.json')['error'])
            self.assertTrue(list((root / 'arms' / arm / 'episodes').glob('*/result.json')))

    def test_adoption_rejects_engineering_failure_even_with_official_zero(self):
        with tempfile.TemporaryDirectory(dir=ROOT) as tmp:
            out = Path(tmp) / 'episode'
            save(out / 'result.json', {'official_score': 0, 'outcome_kind': 'engineering_failure'})
            original = (out / 'result.json').read_bytes()
            native = types.SimpleNamespace(read=read, save=save)
            with self.assertRaisesRegex(ValueError, 'engineering_failure cannot enter scored stream'):
                runner.adopt_episode(native, Path(tmp), {}, 'without_collaboration', {}, {}, out)
            self.assertEqual((out / 'result.json').read_bytes(), original)
            self.assertFalse((out / 'stream-adoption.json').exists())

    def test_resource_limit_before_attempt_does_not_count_as_zero(self):
        result = {'official_score': 0, 'outcome_kind': 'resource_limit',
                  'model_requests': 0, 'executed_batches': 0}
        with self.assertRaisesRegex(ValueError, 'task remains unattempted'):
            runner.require_scored_result(result)
        attempted = dict(result, model_requests=1)
        self.assertIs(runner.require_scored_result(attempted), attempted)


if __name__ == '__main__':
    unittest.main()
