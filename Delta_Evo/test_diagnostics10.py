import json
from pathlib import Path
import tempfile
import unittest

if __package__:
    from .diagnostics10 import summarize, history9
else:
    from diagnostics10 import summarize, history9


def ev(kind, **kw):
    return dict(event=kind, **kw)


def outcome(route='new', **fields):
    row = dict(executed=True, semanticRoute=route, complete=True, stdout='secret', command='secret')
    return ev('outcome', evidence={**row, **fields})


def log(a, events):
    (a/'kz').mkdir(parents=True, exist_ok=True)
    (a/'kz/run.jsonl').write_text(''.join(json.dumps(e)+'\n' for e in events))


class Feedback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_commits_and_followthrough(self):
        a = self.root/'audit'
        start = ev('evo_started', signals=['secret'])
        commit = ev('evo_committed', to='new', signals=['failure', 'secret'], **{'from': 'old'})
        log(a, [
            outcome('old', exitCode=1, noMatch=True),
            ev('semantic_route_switched'), start, ev('evo_skipped', reason='secret'),
            start, ev('semantic_planner_started'), ev('semantic_route_switched'), commit,
            ev('semantic_plan_accepted'), outcome('old'), outcome(executed=False),
            outcome(callId='kz-critic-X'), outcome(jobStage='launch'),
            outcome(checkStatus='public_check_passed'),
            outcome(before='sha256:a', after='sha256:b', failureObserved=True),
            ev('evo_window_end', count=2, interrupted=True), outcome(repeatedObservationCount=3),
            start, ev('semantic_route_switched'), commit, outcome('old'),
            ev('semantic_planner_started'), outcome('new', complete=False, truncated=True)])
        s = summarize(a)
        expected = dict(evo_started=3, evo_committed=2, evo_skipped=1, evo_switched=2,
                        evo_followed=1, after_evidence=2, after_public_passes=1,
                        window_actions=2, interrupted_windows=1, native_switches=1,
                        failures=1, misses=1, after_scope_changes=1, repeats=1, after_repeats=0,
                        signal_failure=2, truncated=1, incomplete=1)
        self.assertEqual({k:s[k] for k in expected}, expected)
        self.assertNotIn('secret', json.dumps(s))
        self.assertTrue(all(type(v) is int for v in s.values()))

    def test_control_and_skips(self):
        a = self.root/'audit'
        log(a, [ev('monitor_review', review={'verdict':'stalled'}), ev('semantic_route_switched'),
                ev('semantic_plan_failed'), outcome(exitCode=1), ev('budget_exhausted')])
        s = summarize(a)
        self.assertEqual([s[k] for k in ('stalls','native_switches','failures',
                                        'planner_failures','budget_exhausted')], [1]*5)
        self.assertEqual((s['evo_committed'], s['after_evidence']), (0, 0))
        (self.root/'job.json').write_text('{"split":"validation"}')
        with self.assertRaises(ValueError):
            summarize(a)

    def triple(self):
        row = dict(task='secret', opening='f'*64, split='train', features=dict(progress='blocked'))
        for i, action in enumerate(('continue', 'deepen', 'contrast')):
            job = f'{i:020x}'
            score = int(i == 2)
            row[('control', 'deepen', 'contrast')[i]] = dict(
                job=job, action=action, score=score, status='scored', opening=row['opening'])
            a = self.root/'runs'/job/'child/audit'
            events = [ev('fork9_ready', view=dict(active='old'), action=action)]
            if i:
                events.append(ev('fork9_selected', to='new' if score else 'old'))
            log(a, events + [outcome('new' if score else 'old')])
            (a/'official.json').write_text(json.dumps(dict(id='secret', score=score)))
        return row

    def test_complete_only(self):
        valid = self.triple()
        incomplete = dict(valid, task='not-a-complete-task', contrast=dict(status='error'))
        (self.root/'train9-triples.json').write_text(json.dumps([valid, incomplete]))
        data = history9(self.root)
        self.assertNotIn('secret', json.dumps(data))
        self.assertEqual([d['trials'] for d in data], [1, 1, 1])
        trial = next(d for d in data if d['action']=='contrast')
        self.assertEqual([trial[k] for k in ('wins','passed','fork9_switched','fork9_followed')], [1]*4)

    def test_reject_mismatched_grade_or_opening_and_duplicate(self):
        row = self.triple()
        for rows in ([dict(row, split='validation')], [row, row],
                     [dict(row, opening='other')], [dict(row, task='other')],
                     [dict(row, control=dict(row['control'], score=1))]):
            (self.root/'train9-triples.json').write_text(json.dumps(rows))
            with self.assertRaises(ValueError):
                history9(self.root)


if __name__ == '__main__':
    unittest.main()
