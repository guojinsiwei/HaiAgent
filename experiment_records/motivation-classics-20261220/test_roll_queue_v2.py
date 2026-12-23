"""Inert fixtures for a rollout after two maintenance releases."""
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import patch

from roll_queue_v2 import LEGACY, create_launch, precheck


class Fault(Exception):
    pass


def write(path, value):
    path.write_text(json.dumps(value), encoding='utf-8')


def read(path):
    return json.loads(path.read_bytes())


class Queue(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = ['p', 0, 'rb']
        self.points = {'p': dict(id='p', task='issue')}
        self.plan = dict(id='frozen', points=list(self.points.values()), arms=['rb'], jobs=[self.job],
                         seconds=7200, turns=32, cap=50)
        self.ident = dict(plan='frozen', task='issue', point='p', arm='rb', repeat=0)
        self.held = False
        self.runner = SimpleNamespace(B=self.root, read=read, save=write, now=lambda:'now', Fault=Fault,
                                      redact=str, run_one=self.solve, grade_one=self.grade,
                                      api=SimpleNamespace(held=lambda:self.held, Client=lambda:object()),
                                      parent=lambda j:self.root / 'runs' / j[0] / str(j[1]) / j[2])
        self.launched = []
        self.errors = []
        self.graded = []
        sleep = patch('roll_queue_v2.time.sleep')
        sleep.start()
        self.addCleanup(sleep.stop)

    def solve(self, folder, seed, point, arm, rep, plan, mem, client):
        self.assertEqual(seed, self.root/'points'/'p')
        self.assertIs(plan, self.plan)
        self.assertEqual(mem, 'memory')
        self.assertFalse(folder.exists())
        folder.mkdir(parents=True)
        self.launched.append(folder.name)
        write(folder / 'started.json', self.ident)
        if self.errors and self.errors[0] == 'sandbox':
            self.errors.pop(0)
            raise TimeoutError('environment timeout')
        client()
        self.assertEqual(read(folder / 'repair.json')['repair_id'], 'new')
        if self.errors:
            self.held = self.errors.pop(0) == 'pause'
            raise Fault('request interrupted')
        return self.solution(folder)

    def grade(self, folder, record):
        self.graded.append(folder.name)
        write(folder / 'official.json', dict(record, score=1, status='graded'))
        return 1

    def solution(self, folder):
        (folder / 'workspace.diff').write_bytes(b'patch')
        record = dict(self.ident, patch_sha=sha256(b'patch').hexdigest())
        write(folder / 'solved.json', record)
        return record

    def put(self, n, release=None, idx=1, failed=True):
        folder = self.runner.parent(self.job) / f'attempt-{n:02d}'
        folder.mkdir(parents=True)
        write(folder / 'started.json', self.ident)
        if release:
            write(folder / 'repair.json', dict(self.ident, repair_attempt=idx, attempt=n, repair_id=release))
        if failed:
            write(folder / 'failed.json', dict(error='interrupted'))
        write(folder / 'physical.jsonl', dict(uid=n, reserve=1))
        return folder

    def check(self):
        return precheck(self.runner, self.plan, 'new')

    def call(self):
        # Reconstruct the launcher on each call to simulate a supervisor restart.
        launch = create_launch(self.runner, 'frozen', 'new')
        return launch(self.job, self.plan, self.points, {'issue':'memory'})

    def test_scored_both_outcomes_immutable(self):
        d = self.put(1, LEGACY, failed=False)
        for score in (0, 1):
            write(d/'official.json', dict(self.solution(d), score=score, status='graded'))
            snapshot = {f:f.read_bytes() for f in d.iterdir()}
            self.assertEqual(self.check()['scored'], 1)
            self.assertEqual(self.call(), score)
            self.assertEqual(snapshot, {f:f.read_bytes() for f in d.iterdir()})
        self.assertFalse(self.launched or self.graded)

    def test_two_epochs_and_initial_failures(self):
        folders = [self.put(1), self.put(2), self.put(3, LEGACY), self.put(4, LEGACY, 2)]
        snapshot = {f:f.read_bytes() for d in folders for f in d.iterdir()}
        self.assertEqual(self.check()['retry'], 1)
        self.errors = ['timeout', 'timeout']
        with self.assertRaises(Fault):
            self.call()
        self.assertEqual(self.launched, ['attempt-05', 'attempt-06'])
        self.assertEqual(snapshot, {f:f.read_bytes() for d in folders for f in d.iterdir()})
        c = self.check()
        self.assertEqual((c['attempts'], c['legacy_repair_attempts'], c['repair_attempts'], c['exhausted']),
                         (6, 2, 2, 1))
        with self.assertRaisesRegex(Fault, 'exhausted'):
            self.call()
        self.assertEqual(len(self.launched), 2)
        with self.assertRaisesRegex(ValueError, 'unknown release'):
            precheck(self.runner, self.plan, 'changed')

    def test_solved_only_grade(self):
        self.put(1, LEGACY)
        d = self.put(2, LEGACY, 2, failed=False)
        self.solution(d)
        write(d/'grade-error.json', {'reason':'old failure'})
        self.assertEqual(self.check()['grade_only'], 1)
        self.assertEqual(self.call(), 1)
        self.assertEqual(self.graded, ['attempt-02'])
        self.assertFalse(self.launched)

    def test_solved_mismatch(self):
        d = self.put(1, failed=False)
        self.solution(d)
        (d / 'workspace.diff').write_bytes(b'other')
        with self.assertRaisesRegex(ValueError, 'patch mismatch'):
            self.call()
        self.assertFalse(self.launched or self.graded)

    def test_fresh_new_sandbox_retry(self):
        self.assertEqual(self.check()['fresh'], 1)
        self.errors = ['sandbox']
        self.assertEqual(self.call(), 1)
        self.assertEqual(self.launched, ['attempt-01','attempt-02'])
        self.assertEqual(self.check()['repair_attempts'], 2)

    def test_hold_across_restart(self):
        self.put(1, LEGACY)
        self.held = True
        with self.assertRaisesRegex(Fault, 'paused'):
            self.call()
        self.assertFalse(self.launched)
        self.held = False
        self.errors = ['pause']
        with self.assertRaises(Fault):
            self.call()
        self.assertEqual(self.check()['repair_attempts'], 1)
        self.held = False
        self.assertEqual(self.call(), 1)
        self.assertEqual(self.launched, ['attempt-02', 'attempt-03'])

    def test_missing_or_conflicting_terminal(self):
        d = self.put(1, LEGACY, failed=False)
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            self.check()
        self.solution(d)
        write(d/'failed.json', {'error':'conflict'})
        with self.assertRaisesRegex(ValueError, 'conflicting'):
            self.call()
        self.assertFalse(self.launched or self.graded)

    def test_release_order_and_id(self):
        with self.assertRaisesRegex(ValueError, 'reused'):
            precheck(self.runner, self.plan, LEGACY)
        self.put(1, 'new')
        self.put(2, LEGACY)
        with self.assertRaisesRegex(ValueError, 'first release after'):
            self.check()

    def test_unknown_first_repair(self):
        self.put(1, 'unverified')
        with self.assertRaisesRegex(ValueError, 'unknown release'):
            self.call()
        self.assertFalse(self.launched)

    def test_count_cannot_skip(self):
        self.put(1, LEGACY)
        self.put(2, 'new', 2)
        with self.assertRaisesRegex(ValueError, 'bad retry count'):
            self.check()

    def test_identity(self):
        d = self.put(1, LEGACY)
        write(d/'started.json', dict(self.ident, repeat=1))
        with self.assertRaisesRegex(ValueError, 'identity mismatch'):
            self.check()

    def test_grade_failure_does_not_trigger_solve(self):
        self.runner.grade_one = lambda d, rec: self.fail('temporary grader failure')
        with self.assertRaises(AssertionError):
            self.call()
        self.runner.grade_one = self.grade
        self.assertEqual(self.check()['grade_only'], 1)
        self.assertEqual(self.call(), 1)
        self.assertEqual(self.launched, ['attempt-01'])


if __name__ == '__main__':
    main()
