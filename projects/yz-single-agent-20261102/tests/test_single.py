import copy
import io
import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from yz_single import SingleAgent, AbortTurn
from yz_single.semantic import Exploration, split_response, check_conditions
from yz_single.boundary import validate_boundary
from yz_single.turn import validate_turn


def value(frame='F0'):
    return {'state': {'facts': ['Search box visible'], 'unknowns': ['Result unknown']},
        'feedback': {'outcome': 'unknown', 'reason': 'No observed effect yet', 'evidence_ids': []},
        'routes': [{'id': 'R1', 'description': 'Use search', 'preconditions': ['Search field visible'],
                    'steps': ['Enter the requested query'], 'status': 'active', 'reason': 'Direct route', 'evidence_ids': []}],
        'selection': {'route_id': 'R1', 'reason': 'Search fits current screen', 'memory_checks': []},
        'experiences': [], 'completion': {'status': 'continue', 'reason': 'Need result', 'frame_ids': [frame]}}


def response(v, code='pyautogui.click(30, 40)'):
    return '## Semantic\n```json\n'+json.dumps(v)+'\n```\n## Observation:\nSearch visible\n## Thought:\nUse search\n## Action:\nClick search\n```python\n'+code+'\n```'


def screenshot(color='white'):
    b = io.BytesIO(); Image.new('RGB', (160, 120), color).save(b, format='PNG'); return b.getvalue()


def condition_check(ident, conditions, frame='F1', status='met', reason='Current screenshot evidence'):
    return {'id': ident, 'conditions': [{'condition': c, 'status': status, 'reason': reason, 'frame_ids': [frame]} for c in conditions]}


class FakeClient:
    def __init__(self, outputs): self.outputs = iter(outputs); self.calls = []
    def complete(self, role, payload): self.calls.append((role, copy.deepcopy(payload))); return next(self.outputs)


class Tests(unittest.TestCase):
    def agent(self, outputs, **cfg):
        t = tempfile.TemporaryDirectory(); self.addCleanup(t.cleanup)
        client = FakeClient(outputs)
        return SingleAgent({'solver_model': 'glm-5.3-flash', 'max_output_tokens': 16384, **cfg}, t.name, client), client

    def test_native_base_one_request_absolute_action(self):
        a, c = self.agent([response(value())], solver_reasoning_effort='high')
        raw, actions, info = a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1); self.assertEqual(c.calls[0][0], 'single_agent')
        self.assertEqual(actions, ['pyautogui.click(30, 40)'])
        self.assertEqual(c.calls[0][1]['reasoning_effort'], 'high')
        self.assertEqual(c.calls[0][1]['max_tokens'], 16384)
        self.assertEqual(info['model_calls'], 1); self.assertIsNone(info['official_score'])
        self.assertIn('## Semantic', raw)

    def test_initial_generation_limit_separate_from_reservation_limit(self):
        a, c = self.agent([response(value())], initial_output_tokens=4096)
        a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(c.calls[0][1]['max_tokens'], 4096)

    def test_feedback_switch_route_and_learn_conditions(self):
        first = value(); second = value('F1')
        second['feedback'] = {'outcome': 'contradicted', 'reason': 'Search failed', 'evidence_ids': ['E1']}
        second['routes'][0]['status'] = 'rejected'
        second['routes'].append({**copy.deepcopy(first['routes'][0]), 'id': 'R2', 'description': 'Browse category'})
        second['selection']['route_id'] = 'R2'
        second['experiences'] = [{'id': 'M1', 'claim': 'Search control was ineffective', 'when': ['This search widget is unresponsive'],
            'outcome': 'ineffective', 'status': 'active', 'reason': 'Actual failed click', 'evidence_ids': ['E1']}]
        a, c = self.agent([response(first), response(second)])
        a.predict('Find tea', {'screenshot': screenshot()}); a.record_feedback('failure', 'Click rejected')
        a.predict('Find tea', {'screenshot': screenshot('gray')})
        self.assertEqual(len(c.calls), 2); self.assertEqual(a.exploration.selection['route_id'], 'R2')
        self.assertEqual(a.exploration.memories['M1']['when'], ['This search widget is unresponsive'])
        self.assertEqual(a.evidence['E1']['receipt']['status'], 'failure')

    def test_unknown_receipt_preserved(self):
        a, _ = self.agent([response(value()), response(value('F1'))])
        a.predict('Find tea', {'screenshot': screenshot()}); a.predict('Find tea', {'screenshot': screenshot('gray')})
        self.assertEqual(a.evidence['E1']['receipt']['status'], 'unknown')

    def test_identical_screenshot_still_has_distinct_transition_frames(self):
        second = value('F1'); second['feedback'].update(outcome='unknown', evidence_ids=['E1'])
        a, c = self.agent([response(value()), response(second)])
        data = screenshot(); a.predict('Find tea', {'screenshot': data})
        a.record_feedback('success'); a.predict('Find tea', {'screenshot': data})
        context = c.calls[-1][1]['messages'][-1]['content'][-1]['text']
        self.assertIn('"frame_ids": ["F0", "F1"]', context)
        self.assertEqual(set(a._supplied_evidence), {'E1'})

    def test_invalid_protocol_no_retries_no_fail_no_commit(self):
        a, c = self.agent(['bad output'])
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1); self.assertEqual(a.actions, []); self.assertEqual(a.exploration.routes, {})

    def test_invalid_gui_no_execution_no_commit(self):
        a, c = self.agent([response(value(), 'open("secret").read()')])
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1); self.assertEqual(a.actions, [])

    def test_termination_consistency(self):
        a, c = self.agent([response(value(), 'computer.terminate(status="success")')])
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1)

    def test_self_reported_done_is_not_official_score(self):
        v = value(); v['completion']['status'] = 'success'
        a, _ = self.agent([response(v, 'computer.terminate(status="success")')])
        _, actions, info = a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(actions, ['DONE']); self.assertIsNone(info['official_score'])
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot()})

    def test_no_cross_task_reuse(self):
        a, c = self.agent([response(value())]); a.predict('Find tea', {'screenshot': screenshot()})
        with self.assertRaises(AbortTurn): a.predict('Other task', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1)

    def test_round_limit_no_extra_call(self):
        a, c = self.agent([response(value())], max_steps=1); a.predict('Find tea', {'screenshot': screenshot()})
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot()})
        self.assertEqual(len(c.calls), 1)

    def test_unknown_evidence_rejected_atomically(self):
        v = value(); v['feedback'].update(outcome='progress', evidence_ids=['E999'])
        e = Exploration()
        with self.assertRaises(ValueError): e.update(v, {}, 'F0')
        self.assertEqual(e.routes, {})

    def test_initial_experience_not_fabricated(self):
        v = value(); v['experiences'] = [{'id': 'M1', 'claim': 'Works', 'when': ['Visible'], 'outcome': 'useful',
            'status': 'active', 'reason': 'Assumed', 'evidence_ids': []}]
        with self.assertRaises(ValueError): Exploration().update(v, {}, 'F0')

    def test_memory_applicability_and_invalidation(self):
        e = Exploration(); v = value()
        m = {'id': 'M1', 'claim': 'Search works', 'when': ['Search visible'], 'outcome': 'useful',
            'status': 'active', 'reason': 'Observed result', 'evidence_ids': ['E1']}
        ev = {'E1': {'receipt': {'status': 'success'}}}; v['experiences'] = [m]
        e = e.update(v, ev, 'F0'); v = value('F1')
        with self.assertRaises(ValueError): e.update(v, ev, 'F1')
        v['selection']['memory_checks'] = [condition_check('M1', m['when'], status='not_met', reason='Widget changed')]
        v['experiences'] = [{**m, 'status': 'invalidated', 'reason': 'New failure', 'outcome': 'ineffective'}]
        updated = e.update(v, ev, 'F1')
        self.assertEqual(updated.memories['M1']['status'], 'invalidated'); self.assertEqual(e.memories['M1']['status'], 'active')

    def test_failed_action_cannot_support_useful_experience(self):
        v = value(); v['experiences'] = [{'id': 'M1', 'claim': 'Works', 'when': ['Visible'], 'outcome': 'useful',
            'status': 'active', 'reason': 'Claim', 'evidence_ids': ['E1']}]
        with self.assertRaises(ValueError): Exploration().update(v, {'E1': {'receipt': {'status': 'failure'}}}, 'F0')

    def test_visible_screenshot_can_support_initial_route(self):
        v = value(); v['feedback']['evidence_ids'] = ['F0']; v['routes'][0]['evidence_ids'] = ['F0']
        self.assertEqual(Exploration().update(v, {}, 'F0', {'F0'}).selection['route_id'], 'R1')

    def test_unprovided_screenshot_cannot_support_route(self):
        v = value(); v['routes'][0]['evidence_ids'] = ['F99']
        with self.assertRaises(ValueError): Exploration().update(v, {}, 'F0', {'F0'})

    def test_screenshot_cannot_replace_transition_for_progress(self):
        v = value(); v['feedback'].update(outcome='progress', evidence_ids=['F0'])
        with self.assertRaises(ValueError): Exploration().update(v, {}, 'F0', {'F0'})

    def test_screenshot_cannot_create_experience(self):
        v = value(); v['experiences'] = [{'id': 'M1', 'claim': 'Works', 'when': ['Visible'], 'outcome': 'useful',
            'status': 'active', 'reason': 'Claim', 'evidence_ids': ['F0']}]
        with self.assertRaises(ValueError): Exploration().update(v, {}, 'F0', {'F0'})

    def test_common_shell_entry_blocked_but_url_typing_allowed(self):
        for command in ('wget https://example.com/image.jpg', 'curl -o image.jpg https://example.com', 'cd /home/user && python run.py'):
            with self.assertRaises(ValueError): validate_boundary(value(), ['pyautogui.write('+repr(command)+')'])
        validate_boundary(value(), ["pyautogui.write('https://example.com/image.jpg')"])
        for query in ('Echo Dot', 'Python course', 'Git tutorial', 'Cat food'):
            validate_boundary(value(), ['pyautogui.write('+repr(query)+')'])

    def test_terminal_route_and_shortcut_rejected(self):
        v = value(); v['routes'][0]['steps'] = ['Download using wget']
        with self.assertRaises(ValueError): validate_boundary(v, ['WAIT'])
        with self.assertRaises(ValueError): validate_boundary(value(), ["pyautogui.hotkey('ctrl','alt','t')"])

    def test_user_turn_reminds_semantic_and_gui_policy(self):
        a, c = self.agent([response(value())]); a.predict('Find tea', {'screenshot': screenshot()})
        tail = c.calls[0][1]['messages'][-1]['content'][-1]['text']
        self.assertIn('COMPLETE semantic JSON', tail); self.assertIn('Never type shell commands', tail)

    def test_unfenced_semantic_json_preserves_content(self):
        raw = response(value()).replace('```json\n', '', 1).replace('\n```\n## Observation', '\n## Observation', 1)
        semantic, native = split_response(raw)
        self.assertEqual(semantic, value()); self.assertTrue(native.startswith('## Observation'))

    def test_partial_or_duplicate_semantic_json_rejected(self):
        for raw in ('## Semantic\n{"state":', '## Semantic\n{"state":1,"state":2}\n## Action:\nx'):
            with self.assertRaises(ValueError): split_response(raw)

    def test_failed_feedback_requires_grounded_experience(self):
        v = value(); v['feedback'].update(outcome='stalled', evidence_ids=['E1'])
        with self.assertRaises(ValueError): Exploration().update(v, {'E1': {'receipt': {'status': 'unknown'}}}, 'F0')

    def test_old_action_cannot_replace_current_feedback(self):
        v = value('F2'); v['feedback'].update(outcome='progress', evidence_ids=['E1'])
        evidence = {'E1': {'frame_ids': ['F0', 'F1']}, 'E2': {'frame_ids': ['F1', 'F2']}}
        with self.assertRaises(ValueError): Exploration().update(v, evidence, 'F2', {'F0', 'F1', 'F2'})
        v['feedback']['evidence_ids'] = ['E1', 'E2']
        self.assertEqual(Exploration().update(v, evidence, 'F2', {'F0', 'F1', 'F2'}).state, v['state'])

    def test_memory_updates_keep_immutable_source_history(self):
        e = Exploration(); v = value(); ev = {'E1': {'receipt': {'status': 'unknown'}, 'frame_ids': ['F0', 'F1']}}
        m = {'id': 'M1', 'claim': 'Tap did not navigate', 'when': ['Settings main list visible'], 'outcome': 'ineffective',
             'status': 'active', 'reason': 'List remains visible', 'evidence_ids': ['E1']}
        v['experiences'] = [m]; e = e.update(v, ev, 'F0')
        ev['E1']['receipt']['status'] = 'failure'
        self.assertEqual(e.provenance['M1'][0]['evidence']['E1']['receipt']['status'], 'unknown')
        v = value('F1'); v['selection']['memory_checks'] = [condition_check('M1', m['when'], status='not_met', reason='Different surface')]
        v['experiences'] = [{**m, 'status': 'invalidated', 'reason': 'Context changed'}]
        new = e.update(v, ev, 'F1')
        self.assertEqual(len(new.provenance['M1']), 2); self.assertEqual(len(e.provenance['M1']), 1)

    def test_retained_route_is_checked_before_action(self):
        first = value(); first['routes'].append({**copy.deepcopy(first['routes'][0]), 'id': 'R2', 'status': 'candidate'})
        second = value('F1')
        a, c = self.agent([response(first), response(second)])
        a.predict('Find tea', {'screenshot': screenshot()})
        a.exploration.routes['R2']['steps'] = ['Download using wget']
        with self.assertRaises(AbortTurn): a.predict('Find tea', {'screenshot': screenshot('gray')})
        self.assertEqual(len(c.calls), 2); self.assertEqual(len(a.actions), 1)

    def test_same_turn_experience_check_after_learning(self):
        v = value('F1'); v['feedback'].update(outcome='stalled', evidence_ids=['E1'])
        v['experiences'] = [{'id': 'X1', 'claim': 'Tap left settings visible', 'when': ['Settings list visible'],
            'outcome': 'ineffective', 'status': 'active', 'reason': 'No navigation observed', 'evidence_ids': ['E1']}]
        v['selection']['memory_checks'] = [condition_check('X1', ['Settings list visible'])]
        ev = {'E1': {'receipt': {'status': 'unknown'}, 'frame_ids': ['F0', 'F1']}}
        e = Exploration().update(v, ev, 'F1', {'F0', 'F1'})
        self.assertIn('X1', e.memories); self.assertIn('X1', e.provenance)

    def test_same_turn_invalid_experience_still_rejected_atomically(self):
        for status, evidence in [('invalidated', ['E1']), ('active', ['E999'])]:
            v = value('F1'); v['experiences'] = [{'id': 'X1', 'claim': 'Tap ineffective', 'when': ['Settings visible'],
                'outcome': 'ineffective', 'status': status, 'reason': 'Result unchanged', 'evidence_ids': evidence}]
            v['selection']['memory_checks'] = [condition_check('X1', ['Settings visible'])]
            e = Exploration()
            with self.assertRaises(ValueError): e.update(v, {'E1': {'receipt': {'status': 'unknown'}}}, 'F1')
            self.assertEqual(e.memories, {})

    def test_current_turn_allows_route_plans_and_answer_before_code(self):
        validate_turn('## Thought:\nFuture plan: search then follow users.\nFINAL_ANSWER: example\n## Action:\nClick search\n```python\npyautogui.click(1,2)\n```\n')

    def test_future_rollout_and_trailing_prose_rejected(self):
        _, native = split_response(response(value()))
        for tail in ('\n# Step: 2\nI see search results.', '\nAssume the user profile opened.', '\n## Action:\nClick Follow'):
            with self.assertRaises(ValueError): validate_turn(native+tail)

    def test_multiple_action_sections_or_code_blocks_rejected(self):
        _, native = split_response(response(value()))
        with self.assertRaises(ValueError): validate_turn(native.replace('## Action:', '## Action:\nFirst action\n## Action:',1))
        with self.assertRaises(ValueError): validate_turn(native+'\n```python\npyautogui.click(3,4)\n```\n')

    def test_heading_text_inside_code_is_not_a_new_turn(self):
        validate_turn('## Action:\nType heading text\n```python\npyautogui.write("# Step 2: text")\n# ## Action: harmless code comment\n```\n')

    def test_runaway_response_never_commits_or_retries(self):
        raw=response(value())+'\n# Step: 2\n## Action:\nClick a guessed result\n```python\npyautogui.click(80,90)\n```\n'
        a,c=self.agent([raw])
        with self.assertRaises(AbortTurn):a.predict('Find tea',{'screenshot':screenshot()})
        self.assertEqual(len(c.calls),1);self.assertEqual(a.actions,[]);self.assertEqual(a.exploration.routes,{})

    def test_all_conditions_met_computes_true(self):
        c=condition_check('X1',['Settings visible','Display row visible'])
        self.assertTrue(check_conditions(c,{'when':['Settings visible','Display row visible']},'F1')['applicable'])

    def test_one_unmet_or_unknown_computes_false(self):
        for status in ('not_met','unknown'):
            c=condition_check('X1',['List page','Search offscreen']);c['conditions'][1]['status']=status
            self.assertFalse(check_conditions(c,{'when':['List page','Search offscreen']},'F1')['applicable'])

    def test_claimed_true_with_failed_condition_rejected(self):
        c=condition_check('X1',['Search offscreen'],status='not_met');c['applicable']=True
        with self.assertRaises(ValueError):check_conditions(c,{'when':['Search offscreen']},'F1')

    def test_legacy_free_form_boolean_check_rejected(self):
        c={'id':'X1','applicable':True,'reason':'Failure condition does not hold now','frame_ids':['F1']}
        with self.assertRaises(ValueError):check_conditions(c,{'when':['Search offscreen']},'F1')

    def test_omitted_rewritten_or_stale_condition_rejected(self):
        for c in [condition_check('X1',[]),condition_check('X1',['Always check target']),condition_check('X1',['Search offscreen'],frame='F0')]:
            with self.assertRaises(ValueError):check_conditions(c,{'when':['Search offscreen']},'F1')

    def test_existing_condition_anchor_survives_same_turn_rewrite(self):
        e=Exploration();m={'id':'X1','claim':'Search failed','when':['Search offscreen'],'outcome':'ineffective','status':'active','reason':'Observed wrong page','evidence_ids':['E1']}
        e.memories={'X1':m};v=value('F1');v['experiences']=[{**m,'when':['Always check target']}]
        v['selection']['memory_checks']=[condition_check('X1',['Always check target'])]
        with self.assertRaises(ValueError):e.update(v,{'E1':{'receipt':{'status':'unknown'}}},'F1')
        self.assertEqual(e.memories['X1']['when'],['Search offscreen'])

    def test_exact_current_frame_symbol_expands_without_mutating_raw(self):
        c=condition_check('X1',['Search offscreen'],frame='CURRENT_FRAME',status='not_met');raw=copy.deepcopy(c)
        normalized=check_conditions(c,{'when':['Search offscreen']},'F9')
        self.assertFalse(normalized['applicable']);self.assertEqual(normalized['conditions'][0]['frame_ids'],['F9'])
        self.assertEqual(c,raw)
        for wrong in ('F0','F99','CURRENT_SCREEN'):
            with self.assertRaises(ValueError):check_conditions(condition_check('X1',['Search offscreen'],frame=wrong),{'when':['Search offscreen']},'F9')

    def test_prompt_current_frame_placeholder_rendered(self):
        a,c=self.agent([response(value())]);a.predict('Find tea',{'screenshot':screenshot()})
        prompt=c.calls[0][1]['messages'][0]['content']
        self.assertNotIn('CURRENT_FRAME',prompt);self.assertIn('"frame_ids":["F0"]',prompt)


if __name__ == '__main__': unittest.main()
