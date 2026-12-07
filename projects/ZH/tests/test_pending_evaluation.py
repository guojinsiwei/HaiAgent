import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / '.test-tmp'
TEMP.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / 'ablation/online'))
from pending_evaluation import choose_evaluation_candidate


class PendingEvaluationTests(unittest.TestCase):
    def state(self):
        parent = {'id': 'parent', 'experiences': [], 'workflow': {'entry': 'base'}}
        versions = {'parent': parent}
        for name in ('older', 'newer', 'fresh'):
            versions[name] = {'id': name, 'parent': 'parent', 'experiences': [],
                              'workflow': {'entry': name}, 'quarantined': False}
        return {'active': 'parent', 'versions': versions, 'reports': {}, 'history': []}

    def save(self, root, index, value):
        path = root / str(index) / 'summary.json'
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps(value), encoding='utf-8')

    def test_retry_old_candidate_without_new_learning_and_keep_records_untouched(self):
        state = self.state()
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            root = Path(tmp)
            self.save(root, 10, {'learning': {'candidate': state['versions']['older']},
                                 'evaluation': {'status': 'blocked_coverage'}})
            before = (root / '10/summary.json').read_bytes()
            result = choose_evaluation_candidate(state, 'parent', None, root, 20)
            self.assertEqual(result['candidate_id'], 'older')
            self.assertEqual(result['origin'], 'pending')
            self.assertEqual((root / '10/summary.json').read_bytes(), before)
            result['candidate']['workflow']['entry'] = 'test-copy'
            self.assertEqual(state['versions']['older']['workflow']['entry'], 'older')

    def test_one_opportunity_rotates_deferred_new_candidates_without_starvation(self):
        state = self.state()
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            root = Path(tmp)
            self.save(root, 10, {'learning': {'candidate': state['versions']['older']},
                                 'evaluation': {'status': 'blocked_coverage'}})
            result = choose_evaluation_candidate(state, 'parent', state['versions']['newer'], root, 20)
            self.assertEqual(result['candidate_id'], 'older')
            self.assertEqual(result['deferred_candidate_ids'], ['newer'])
            self.save(root, 20, {'learning': {'candidate': state['versions']['newer']},
                                 'evaluation_selection': {key: value for key, value in result.items() if key != 'candidate'},
                                 'evaluation': {'candidate_id': 'older', 'status': 'blocked_coverage'}})
            result = choose_evaluation_candidate(state, 'parent', state['versions']['fresh'], root, 30)
            self.assertEqual(result['candidate_id'], 'newer')
            self.save(root, 30, {'evaluation_selection': {key: value for key, value in result.items() if key != 'candidate'},
                                 'evaluation': {'candidate_id': 'newer', 'status': 'blocked_coverage'}})
            result = choose_evaluation_candidate(state, 'parent', None, root, 40)
            self.assertEqual(result['candidate_id'], 'older')
            self.assertEqual(set(result['deferred_candidate_ids']), {'newer', 'fresh'})

    def test_stale_quarantined_and_terminal_candidates_never_implicitly_restart(self):
        for status in ('rejected', 'failed', 'indeterminate', 'blocked_budget', 'queued', 'running', 'promoted'):
            with self.subTest(status=status), tempfile.TemporaryDirectory(dir=TEMP) as tmp:
                root = Path(tmp);state = self.state()
                self.save(root, 10, {'learning': {'candidate': state['versions']['older']},
                                     'evaluation': {'status': status}})
                result = choose_evaluation_candidate(state, 'parent', state['versions']['older'], root, 20)
                self.assertIsNone(result['candidate'])
                self.assertEqual(result['skipped_candidates'][0]['reason'], status)
        for field, value, reason in (('parent', 'old-parent', 'stale_parent'), ('quarantined', True, 'quarantined')):
            with self.subTest(field=field), tempfile.TemporaryDirectory(dir=TEMP) as tmp:
                state = self.state();state['versions']['older'][field] = value
                result = choose_evaluation_candidate(state, 'parent', state['versions']['older'], tmp, 10)
                self.assertIsNone(result['candidate']);self.assertEqual(result['skipped_candidates'][0]['reason'], reason)

    def test_collaboration_notes_do_not_consume_pending_runtime_validation(self):
        state = self.state()
        state['versions']['fresh']['workflow'] = copy.deepcopy(state['versions']['parent']['workflow'])
        state['versions']['fresh']['experiences'] = [{'kind': 'collaboration', 'lesson': 'inspect handoff'}]
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            root = Path(tmp)
            self.save(root, 10, {'learning': {'candidate': state['versions']['older']},
                                 'evaluation': {'status': 'blocked_coverage'}})
            result = choose_evaluation_candidate(state, 'parent', state['versions']['fresh'], root, 20)
            self.assertEqual(result['candidate_id'], 'older')
            self.assertEqual(result['skipped_candidates'], [{'candidate_id': 'fresh', 'reason': 'hypotheses_only_no_runtime_change'}])

    def test_report_rejection_and_parent_change_override_missing_summary(self):
        state = self.state()
        state['reports']['report'] = {'eligible': False, 'report': {'candidate_id': 'fresh'}}
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            result = choose_evaluation_candidate(state, 'parent', state['versions']['fresh'], tmp, 20)
            self.assertIsNone(result['candidate'])
            state['active'] = 'fresh'
            with self.assertRaisesRegex(ValueError, 'stale evaluation parent'):
                choose_evaluation_candidate(state, 'parent', None, tmp, 20)

    def test_independent_lane_survives_other_lane_publication_and_needs_rebase(self):
        state=self.state()
        state['versions']['task-active']={'id':'task-active','parent':'parent',
            'experiences':[{'id':'lesson','kind':'task'}],'workflow':{'entry':'base'}}
        state['active']='task-active'
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            result=choose_evaluation_candidate(state,'task-active',state['versions']['fresh'],tmp,20,lane='workflow')
        self.assertEqual(result['candidate_id'],'fresh')
        self.assertTrue(result['requires_rebase'])
        state['versions']['task-active']['workflow']={'entry':'other-graph'}
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            result=choose_evaluation_candidate(state,'task-active',state['versions']['fresh'],tmp,20,lane='workflow')
        self.assertIsNone(result['candidate'])
        self.assertEqual(result['skipped_candidates'][0]['reason'],'same_lane_changed_requires_new_learning')

    def test_separate_queues_read_nested_status_and_do_not_repeat_failed_derivative(self):
        state=self.state()
        state['versions']['task']={'id':'task','parent':'parent','experiences':[{'id':'x','kind':'task'}],
                                   'workflow':{'entry':'base'}}
        state['versions']['derived']={**state['versions']['older'],'id':'derived'}
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            root=Path(tmp)
            self.save(root,10,{'learning':{'lanes':{
                'task':{'candidate':state['versions']['task']},'workflow':{'candidate':state['versions']['older']}}},
                'evaluations':{'task':{'evaluation':{'status':'blocked_coverage','candidate_id':'task'}},
                    'workflow':{'evaluation':{'status':'rejected','candidate_id':'derived','origin_candidate_id':'older'}}}})
            task=choose_evaluation_candidate(state,'parent',None,root,20,lane='task')
            workflow=choose_evaluation_candidate(state,'parent',None,root,20,lane='workflow')
        self.assertEqual(task['candidate_id'],'task')
        self.assertIsNone(workflow['candidate'])
        self.assertEqual(workflow['skipped_candidates'][0]['reason'],'rejected')

    def test_stale_collaboration_notes_never_create_runtime_validation(self):
        state=self.state()
        state['versions']['fresh']['workflow']={'entry':'base'}
        state['versions']['fresh']['experiences']=[{'id':'note','kind':'collaboration'}]
        state['versions']['task-active']={'id':'task-active','parent':'parent','experiences':[{'id':'x','kind':'task'}],
                                          'workflow':{'entry':'base'}}
        state['active']='task-active'
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            result=choose_evaluation_candidate(state,'task-active',state['versions']['fresh'],tmp,20,lane='workflow')
        self.assertIsNone(result['candidate'])
        self.assertEqual(result['skipped_candidates'][0]['reason'],'hypotheses_only_no_runtime_change')


if __name__ == '__main__':
    unittest.main()
