"""Offline regressions for duplicate screenshot and repair prompt transport."""
import base64
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from additive.agent import COMMON, PROMPTS, MinimalGUIAgent
from additive.config import make_config


class OfflineClient:
    live = False

    def __init__(self, answers=None):
        self.answers = iter(answers) if answers is not None else None
        self.calls = []

    def complete(self, role, messages):
        self.calls.append((role, copy.deepcopy(messages)))
        if self.answers is not None:
            return next(self.answers)
        if role == 'converter':
            return {'app': 'editor', 'surface': 'form', 'facts': ['field visible'], 'unknowns': []}
        if role == 'monitor':
            return {'verdict': 'progress', 'reason': 'field remains visible'}
        if role == 'planner':
            return route()
        if role == 'remember':
            return {'records': []}
        return {'action': {'type': 'wait'}}


def route():
    return {'hypothesis': 'edit field', 'steps': ['fill visible field'],
            'progress_signal': 'field changes', 'abandon_when': 'field absent'}


def image_bytes(messages):
    return [base64.b64decode(item['image_url']['url'].split(',', 1)[1])
            for item in messages[1]['content'] if item['type'] == 'image_url']


def labels(messages):
    return ' '.join(item['text'] for item in messages[1]['content'][1:]
                    if item['type'] == 'text')


class PromptEfficiencyAgentTests(unittest.TestCase):
    def test_equal_bytes_send_one_image_for_monitor_and_remember_without_changing_trace(self):
        client = OfflineClient()
        agent = MinimalGUIAgent(make_config('full'), client)
        previous = b'identical frame bytes'
        current = bytes(bytearray(previous))
        first_action = agent.next_action('edit field', previous)
        agent.observe_result(previous, first_action, current, 'unchanged frame; inspect GUI')
        transitions = copy.deepcopy(agent.transitions)

        self.assertEqual(agent.next_action('edit field', current), {'type': 'wait'})
        self.assertEqual([role for role, _ in client.calls],
                         ['converter', 'planner', 'solver', 'converter', 'monitor', 'remember', 'solver'])
        for role, messages in client.calls:
            with self.subTest(role=role):
                self.assertEqual(image_bytes(messages), [current])
                if role in ('monitor', 'remember'):
                    self.assertIn('byte-for-byte identical', labels(messages))
                    self.assertIn('before', labels(messages).lower())
                    self.assertIn('current', labels(messages).lower())
                else:
                    self.assertNotIn('byte-for-byte identical', labels(messages))
        self.assertEqual(agent.transitions, transitions)
        trace = agent.trajectory('task', 'edit field', 'train', True)
        self.assertEqual(trace['transitions'], transitions)
        self.assertEqual(trace['requests'], 7)
        self.assertEqual(transitions[0]['before_sha256'], hashlib.sha256(previous).hexdigest())
        self.assertEqual(transitions[0]['observation_sha256'], hashlib.sha256(current).hexdigest())
        for event, (_, messages) in zip(trace['events'], client.calls):
            self.assertEqual(event['input'], json.loads(messages[1]['content'][0]['text']))

    def test_different_bytes_keep_both_images_in_before_after_order(self):
        client = OfflineClient()
        agent = MinimalGUIAgent(make_config('full'), client)
        before, after = b'frame with metadata A', b'frame with metadata B'
        action = agent.next_action('edit field', before)
        agent.observe_result(before, action, after)
        agent.next_action('edit field', after)

        for role, messages in client.calls:
            if role in ('monitor', 'remember'):
                with self.subTest(role=role):
                    self.assertEqual(image_bytes(messages), [before, after])
                    self.assertNotIn('byte-for-byte identical', labels(messages))
                    self.assertIn('Previous screenshot', labels(messages))
                    self.assertIn('Current screenshot', labels(messages))

    def test_first_frame_has_no_previous_frame_claim(self):
        client = OfflineClient()
        agent = MinimalGUIAgent(make_config('baseline'), client)
        agent.next_action('edit field', b'first frame')
        self.assertEqual(image_bytes(client.calls[0][1]), [b'first frame'])
        self.assertEqual(labels(client.calls[0][1]), '')

    def test_payload_json_is_compact_without_changing_task_text(self):
        client = OfflineClient()
        agent = MinimalGUIAgent(make_config('baseline'), client)
        instruction = '原文: 空格, 请保留'
        agent.next_action(instruction, b'frame')
        text = client.calls[0][1][1]['content'][0]['text']
        self.assertEqual(text, '{"task":"原文: 空格, 请保留","transitions":[]}')
        self.assertEqual(agent.events[0]['input'], {'task': instruction, 'transitions': []})

    def test_repair_reuses_original_system_and_compacts_rejected_json(self):
        bad = {'action': {'type': 'wait'}, 'note': '原文: 空格, 不改'}
        good = {'action': {'type': 'wait'}, 'route_verdict': 'uncertain',
                'route': route(), 'local_experiences': []}
        client = OfflineClient([bad, good])
        agent = MinimalGUIAgent(make_config('full', design='solver_seed_v1'), client)
        self.assertEqual(agent.next_action('edit field', b'frame'), {'type': 'wait'})
        first, second = client.calls[0][1], client.calls[1][1]
        self.assertEqual(second[0], first[0])
        self.assertEqual(second[1], first[1])
        self.assertEqual(second[-2], {'role': 'assistant',
                         'content': '{"action":{"type":"wait"},"note":"原文: 空格, 不改"}'})
        repair = second[-1]['content']
        self.assertIn('original system', repair.lower())
        self.assertNotIn(COMMON, repair)
        self.assertNotIn(PROMPTS['solver'], repair)
        self.assertNotIn('In this SAME Solver response', repair)
        self.assertLess(len(repair), len(first[0]['content']))
        self.assertIn('No proposed GUI action has executed', repair)
        self.assertIn('route_verdict', repair)
        self.assertIn('route_review_required=true', repair)
        self.assertIn('local_experiences', repair)
        self.assertIn('ONLY admissible source_steps are []', repair)
        self.assertIn('integer wheel ticks in [-10,10]', repair)
        self.assertEqual(agent.events[0]['output'], bad)
        self.assertEqual(agent.events[0]['protocol_status'], 'rejected')
        self.assertEqual(agent.events[1]['protocol_status'], 'accepted')
        self.assertEqual(agent.transitions, [])
        self.assertEqual(agent.memory.records, [])

    def test_non_solver_repair_keeps_same_frame_without_solver_contract(self):
        client = OfflineClient([
            {'app': '', 'surface': 'form', 'facts': [], 'unknowns': []},
            {'app': 'editor', 'surface': 'form', 'facts': [], 'unknowns': []},
            route(), {'action': {'type': 'wait'}},
        ])
        agent = MinimalGUIAgent(make_config('exploration'), client)
        self.assertEqual(agent.next_action('edit field', b'frame'), {'type': 'wait'})
        self.assertEqual([role for role, _ in client.calls], ['converter', 'converter', 'planner', 'solver'])
        first, second = client.calls[0][1], client.calls[1][1]
        self.assertEqual(second[:2], first)
        repair = second[-1]['content']
        self.assertIn('original system', repair.lower())
        self.assertNotIn(COMMON, repair)
        self.assertNotIn(PROMPTS['converter'], repair)
        self.assertNotIn('route_verdict', repair)
        self.assertNotIn('local_experiences', repair)
        self.assertNotIn('pyautogui', repair)
        self.assertEqual(agent.transitions, [])


if __name__ == '__main__':
    unittest.main()
