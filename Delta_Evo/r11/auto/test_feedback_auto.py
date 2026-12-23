import json
import unittest

from feedback_auto import ARMS, COUNTS, FLAGS, summarize


def pair(n, a, b):
    domain = ['swegym', 'appworld'][n % 2]
    task = f'{domain}:private-task-{n}'
    cases = {}
    for label, score in zip(ARMS, (a, b)):
        case = dict(job=f'private-job-{n}-{label}', label=label, task=task)
        if score is None:
            case.update(status='error', reason='private error')
        else:
            case.update(status='scored', score=score, environment='private-env')
        cases[label] = case
    return dict(task=task, split='train', domain=domain, cases=cases)


def features(case):
    return dict(evo_switched=2, evo_followed=3, evo_kept=1,
                contexts={'evo_switch': {'followed': 2}},
                command='private command',
                examples=[dict(context=['failure','stalled','private text'], decision='evo_switch',
                               before=['search?', 'read=', 'check!'], after=['edit*', 'check+'])])


class Feedback(unittest.TestCase):
    def test_paired_evidence(self):
        rows = [pair(0, 0, 1), pair(1, 1, 0), pair(2, 1, 1), pair(3, 0, 0), pair(4, 1, None)]
        calls = []
        def read(case):
            calls.append(case['job'])
            return features(case)
        data = summarize(rows, read)
        self.assertEqual([data[k] for k in ('assigned','matched','missing','won','lost','tied',
                                            'candidate_passed','incumbent_passed')], [5,4,1,1,1,2,2,2])
        self.assertEqual(data['by_domain'], {'appworld':2,'swegym':2})
        self.assertEqual(len(calls), 8)
        self.assertNotIn('private', json.dumps(data))
        example = data['evidence'][0]['candidate']
        self.assertEqual(example['score'], 1)
        self.assertEqual(example['windows'], ['fsXs?r=t!>e*t+'])
        self.assertEqual(example['counts'][data['columns'].index('evo_switch_followed')], 2)

    def test_skip_incomplete_pair(self):
        result = summarize([pair(1, None, 1), pair(2, 0, None)], lambda _: self.fail())
        self.assertEqual((result['matched'],result['won'],result['lost'],result['evidence']), (0,0,0,[]))

    def test_manifest_checked_before_read(self):
        for field, value in [('split','validation'), ('domain','private')]:
            with self.assertRaises(ValueError):
                summarize([pair(1,0,1), dict(pair(2,0,1), **{field:value})], lambda _: self.fail())
        for field, value in [('split','validation'), ('label','incumbent'), ('task','other'),
                             ('job','private-job-1-incumbent'), ('job','private-job-2-incumbent'),
                             ('environment','other'), ('environment',None), ('score',True), ('score',0.5)]:
            r = pair(2, 1, 1)
            r['cases']['candidate'][field] = value
            with self.assertRaises(ValueError):
                summarize([pair(1,0,None),r], lambda _: self.fail())
        with self.assertRaises(ValueError):
            summarize([pair(2,1,0),pair(2,1,1)], lambda _: self.fail())

    def test_redaction(self):
        for x in [dict(split='validation'), dict(prefix_state='unmatched'), dict(evo_started='private'),
                  dict(examples=[dict(before=['read private'],after=[],context=[],decision='continue')])]:
            with self.assertRaises(ValueError):
                summarize([pair(1,1,1)], lambda _: x)

    def test_size_bound(self):
        window = dict(context=list(FLAGS), decision='evo_switch',
                      before=['check+!?=*']*4, after=['search+!?=*']*6)
        large = dict.fromkeys(COUNTS,999999)
        large.update(examples=[window]*4, contexts={'evo_switch':{'followed':999999}})
        data = summarize([pair(i,0,1) for i in range(8)], lambda _:large)
        self.assertLess(len(json.dumps(data).encode()), 10_000)


if __name__=='__main__':
    unittest.main()
