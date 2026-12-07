"""Repair the complete inline contract without inventing GUI/evidence history."""
import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from additive.agent import MinimalGUIAgent, ProtocolFailure
from additive.config import make_config


def route():
    return dict(hypothesis='edit field', steps=['fill visible field'],
                progress_signal='field changes', abandon_when='field absent')


class Client:
    live = False
    def __init__(self, answers):
        self.answers = iter(answers)
        self.messages = []
    def complete(self, role, messages):
        self.messages.append(copy.deepcopy(messages))
        return next(self.answers)


class ProtocolRepairContractTests(unittest.TestCase):
    def test_initial_route_failure_repair_includes_full_inline_contract(self):
        bad = {'action': {'type': 'gui', 'code': 'pyautogui.click(10,20)'}}
        good = {**bad, 'route_verdict': 'uncertain', 'route': route(), 'local_experiences': []}
        c = Client([bad, good])
        a = MinimalGUIAgent(make_config('full', design='solver_seed_v1'), c)
        self.assertEqual(a.next_action('edit field', b'frame')['type'], 'gui')
        repair = c.messages[1][-1]['content']
        self.assertIn('route_verdict', repair)
        self.assertIn('route_review_required=true', repair)
        self.assertIn('local_experiences', repair)
        self.assertIn('ONLY admissible source_steps are []', repair)
        self.assertEqual(a.transitions, [])
        self.assertEqual(a.memory.records, [])

    def test_repair_only_allows_displayed_completed_step_ids(self):
        lesson = dict(condition='field', lesson='verify field', avoid_when='', source_steps=[99])
        answer = {'action': {'type': 'gui', 'code': 'pyautogui.click(10,20)'},
                  'local_experiences': [lesson]}
        fixed = copy.deepcopy(answer)
        fixed['local_experiences'][0]['source_steps'] = [5]
        c = Client([answer, fixed])
        a = MinimalGUIAgent(make_config('local_memory', design='solver_seed_v1'), c)
        for _ in range(5):
            a.observe_result(b'before', {'type': 'wait'}, b'after')
        a.next_action('edit field', b'frame')
        payload = json.loads(c.messages[0][1]['content'][0]['text'])
        self.assertEqual(payload['accepted_source_steps'], [3, 4, 5])
        self.assertIn('ONLY admissible source_steps are [3, 4, 5]', c.messages[1][-1]['content'])
        self.assertEqual(a.memory.records[0]['source_steps'], [5])

    def test_invalid_sources_still_fail_and_do_not_mutate_memory(self):
        answer = {'action': {'type': 'wait'}, 'local_experiences': [
            dict(condition='x', lesson='fake', avoid_when='', source_steps=[1])]}
        a = MinimalGUIAgent(make_config('local_memory', design='solver_seed_v1'), Client([answer, answer]))
        with self.assertRaises(ProtocolFailure):
            a.next_action('edit field', b'frame')
        self.assertEqual(a.memory.records, [])
        self.assertEqual(a.transitions, [])

    def test_disabled_mechanisms_stay_out_of_baseline_repairs(self):
        c = Client([{'action': {'type': 'gui', 'code': 'pyautogui.scroll(100)'}},
                    {'action': {'type': 'gui', 'code': 'pyautogui.scroll(3)'}}])
        a = MinimalGUIAgent(make_config('baseline', design='solver_seed_v1'), c)
        a.next_action('scroll down', b'frame')
        repair = c.messages[1][-1]['content']
        for key in ['route_verdict', 'local_experiences', 'cross_task_experiences']:
            self.assertNotIn(key, repair)
        self.assertIn('integer wheel ticks in [-10,10]', repair)

    def test_full_and_task_memory_still_share_pre_evolution_messages(self):
        messages = []
        answer = {'action': {'type': 'wait'}, 'route_verdict': 'uncertain', 'route': route()}
        for arm in ['task_memory', 'full']:
            c = Client([answer])
            MinimalGUIAgent(make_config(arm, design='solver_seed_v1'), c).next_action('edit', b'frame')
            messages.append(c.messages)
        self.assertEqual(messages[0], messages[1])


if __name__ == '__main__':
    unittest.main()
