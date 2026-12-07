"""Offline regressions for observed answer-loss and terminal-action faults."""
from pathlib import Path
import ast
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'source'))
from additive.protocol import normalize_typed_action
from additive.web_answer import validate_answer
from additive.actions import normalize_action
from additive.agent import MinimalGUIAgent, ProtocolFailure
from additive.config import make_config


class ScriptedClient:
    live = False
    model = 'glm-5.3-flash'
    reasoning_effort = 'low'

    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = 0

    def complete(self, role, messages):
        self.requests += 1
        return next(self.replies)


class RegressionTests(unittest.TestCase):
    def test_native_agent_repairs_abandonment_before_dispatch(self):
        client = ScriptedClient([{'action': {'type': 'fail'}},
                                 {'action': {'type': 'gui', 'code': 'pyautogui.click(10,20)'}}])
        agent = MinimalGUIAgent(make_config('baseline', design='solver_seed_v1'), client)
        action = agent.next_action('Open the visible folder', b'offline frame')
        self.assertEqual(action['type'], 'gui')
        self.assertEqual(client.requests, 2)
        self.assertEqual(agent.events[0]['protocol_status'], 'rejected')

    def test_native_web_agent_repairs_plain_text_answer(self):
        result = {'task_type': 'RETRIEVE', 'status': 'SUCCESS',
                  'retrieved_data': ['observed item'], 'error_details': None}
        client = ScriptedClient([{'action': {'type': 'done', 'answer': 'observed item'}},
                                 {'action': {'type': 'done', 'answer': result}}])
        agent = MinimalGUIAgent(make_config('baseline', design='solver_seed_v1'), client)
        agent.answer_protocol = 'webarena_verified'
        action = agent.next_action('Report the visible item', b'offline frame')
        self.assertEqual(validate_answer(action['answer']), result)
        self.assertEqual(client.requests, 2)

    def test_native_repeated_abandonment_is_protocol_failure(self):
        client = ScriptedClient([{'action': {'type': 'fail'}}] * 3)
        agent = MinimalGUIAgent(make_config('baseline', design='solver_seed_v1'), client)
        with self.assertRaises(ProtocolFailure):
            agent.next_action('Open the folder', b'offline frame')
        self.assertEqual(client.requests, 3)
        self.assertIsNone(agent.pending_action)

    def test_literal_mouse_and_keyboard_aliases(self):
        self.assertEqual(normalize_action('pyautogui.tripleClick(160,186)'),
                         ['pyautogui.click(x=160, y=186, clicks=3)'])
        self.assertEqual(normalize_action("pyautogui.hotkey('ctrl','plus')"),
                         ["pyautogui.hotkey('ctrl', '+')"])
    def test_abandonment_aliases_rejected(self):
        for kind in ('fail', 'FAIL', 'infeasible'):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                normalize_typed_action({'action': {'type': kind}})

    def test_empty_terminal_code_is_semantically_empty(self):
        for value in ('', None):
            result = normalize_typed_action({'action': {'type': 'done', 'code': value, 'answer': 'observed'}})
            self.assertEqual(result['action'], {'type': 'done', 'answer': 'observed'})

    def test_nonempty_terminal_code_rejected(self):
        with self.assertRaises(ValueError):
            normalize_typed_action({'action': {'type': 'done', 'code': 'pyautogui.click(1,2)'}})

    def test_web_structured_answer_reaches_public_extractor(self):
        answer = {'task_type': 'RETRIEVE', 'status': 'SUCCESS',
                  'retrieved_data': [{'title': 'A regular or me', 'rating': 4}], 'error_details': None}
        for value in (answer, json.dumps(answer)):
            normalized = normalize_typed_action({'action': {'type': 'done', 'answer': value}})
            self.assertEqual(validate_answer(normalized['action']['answer']), answer)

    def test_unstructured_web_answer_cannot_terminate(self):
        for value in ('Quest Lumaflex Band', '[]', '{}', 'null'):
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                validate_answer(value)

    def test_failure_status_cannot_bypass_abandonment_rule(self):
        value = {'task_type': 'RETRIEVE', 'status': 'UNKNOWN_ERROR', 'retrieved_data': [], 'error_details': 'give up'}
        with self.assertRaises(ValueError):
            validate_answer(json.dumps(value))

    def test_protocol_exception_never_returns_fail(self):
        tree = ast.parse((ROOT / 'native_base.py').read_text())
        handler = next(n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)
                       and isinstance(n.type, ast.Name) and n.type.id == 'ProtocolFailure')
        self.assertTrue(any(isinstance(n, ast.Raise) for n in ast.walk(handler)))
        self.assertFalse(any(isinstance(n, ast.Return) for n in ast.walk(handler)))


if __name__ == '__main__':
    unittest.main()
