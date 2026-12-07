"""Regressions from the real 15-task failure: quotation, provenance and role repair."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sage3 import Reply, Settings, Trace, run
from sage3.core import object_reply
from sage3.maintenance import ProtocolRecovery, RepairPolicy
from sage3.roles import normalize_reply, quoted_substring, validate_converter, validate_monitor
from test_sage3 import CLICK, DONE, Desktop, Model


class RoleRecoveryTests(unittest.TestCase):
    def test_real_quote_wrapper_and_escaping_variants_recover_exact_substrings(self):
        goal = 'Save only the numeric result in "result.txt". Use C:\\new\\test.txt.'
        for text, expected in [
                ('"Save only the numeric result"', 'Save only the numeric result'),
                (json.dumps('Save only the numeric result in "result.txt"'), 'Save only the numeric result in "result.txt"'),
                ('"Save only the numeric result in \\\"result.txt\\\""', 'Save only the numeric result in "result.txt"'),
                ('C:\\new\\test.txt', 'C:\\new\\test.txt'),
                ('"result.txt"', '"result.txt"')]:
            with self.subTest(text=text):
                self.assertEqual(quoted_substring(text, goal), expected)

    def test_invented_constraints_are_filtered_without_removing_original_task(self):
        goal = 'Hide the left dock inside GIMP and save "work.xcf".'
        raw = {'obligations': ['hide dock'], 'constraints': ['The target is the Ubuntu dock icon', '"work.xcf"']}
        value = normalize_reply('converter', raw, {'original_task': goal})
        validate_converter(value, original_task=goal)
        self.assertEqual(value['constraints'], ['"work.xcf"'])
        self.assertEqual(raw['constraints'][0], 'The target is the Ubuntu dock icon')
        with self.assertRaises(ValueError):
            validate_converter(raw, original_task=goal)

    def test_monitor_echoed_metadata_is_ignored_and_unknown_fields_still_fail(self):
        raw = {'progress': True, 'replan': False, 'evidence': 'visible', 'checkpoints': [
            {'item': 'saved', 'status': 'pending', 'evidence': 'not saved yet', 'frame': 'invented', 'action': 999}]}
        value = normalize_reply('monitor', raw, {})
        validate_monitor(value)
        self.assertEqual(set(value['checkpoints'][0]), {'item', 'status', 'evidence'})
        for bad in ({'extra': True}, {'status': 'done|pending|blocked'}):
            raw['checkpoints'][0].update(bad)
            with self.assertRaises(ValueError):
                validate_monitor(normalize_reply('monitor', raw, {}))

    def test_checkpoints_sent_to_roles_exclude_provenance_and_runtime_owns_it(self):
        model = Model([CLICK, CLICK, DONE])
        original = model.complete
        def complete(role, state, images):
            if role == 'monitor':
                return Reply(json.dumps({'progress': True, 'replan': False, 'evidence': 'visible', 'checkpoints': [
                    {'item': 'file', 'status': 'pending', 'evidence': 'visible', 'frame': 'forged', 'action': 999}]}), 100, 20)
            return original(role, state, images)
        model.complete = complete
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/'case')
            result = run('green', Desktop(), model, trace=trace)
            self.assertEqual(result.status, 'verified')
            states = [state for role, state, _ in model.requests if role in {'planner', 'solver'} and state.get('checkpoints')]
            self.assertTrue(states)
            self.assertTrue(all(set(state['checkpoints'][0]) == {'item', 'status', 'evidence'} for state in states))
            events = [json.loads(line) for line in (trace.directory/'events.jsonl').read_text().splitlines()]
            stored = [e['items'][0] for e in events if e['event'] == 'checkpoints']
            self.assertTrue(all(point['frame'] != 'forged' and point['action'] != 999 for point in stored))

    def test_unclosed_role_fence_uses_assistance_and_continues_with_project_limit(self):
        model = Model()
        original = model.complete
        contract = {'obligations': ['green'], 'constraints': []}
        def complete(role, state, images):
            if role == 'converter':
                return Reply('```json\n'+json.dumps(contract), 100, 20)
            if role == 'repair':
                self.assertEqual(images, [])
                return Reply(json.dumps(contract), 70, 15)
            return original(role, state, images)
        model.complete = complete
        with TemporaryDirectory() as tmp:
            trace = Trace(Path(tmp)/'case')
            result = run('green', Desktop(), model, settings=Settings(max_calls=7), trace=trace, repair=RepairPolicy())
            self.assertEqual(result.status, 'verified')
            self.assertEqual((result.project_calls, result.repair_calls, result.repaired_role_replies), (7, 1, 1))
            self.assertEqual((result.project_tokens, result.repair_input_tokens+result.repair_output_tokens), (840, 85))
            records = [json.loads(line) for line in (trace.directory/'repairs.jsonl').read_text().splitlines()]
            self.assertTrue(any(e['event'] == 'validated' and e['kind'] == 'role' for e in records))

    def test_role_repair_cannot_change_boolean_evidence_or_add_a_missing_field(self):
        literal = {'progress': False, 'replan': True, 'evidence': 'not saved', 'checkpoints': []}
        for changed in ({**literal, 'progress': True}, {**literal, 'evidence': 'saved'}, {**literal, 'replan': 1}):
            with self.subTest(changed=changed), TemporaryDirectory() as tmp:
                recovery = ProtocolRecovery(RepairPolicy(attempts_per_error=1), Path(tmp)/'repairs.jsonl')
                value = recovery.repair_role('```json\n'+json.dumps(literal), 'syntax', 'monitor', {}, validate_monitor,
                                             'frame', 1, lambda state: json.dumps(changed))
                self.assertIsNone(value)
                self.assertEqual(recovery.calls, 1)
        for raw in ('{"progress":true}', '{"progress":true,"progress":false}', json.dumps(literal)+' '+json.dumps(literal)):
            with self.subTest(raw=raw), TemporaryDirectory() as tmp:
                recovery = ProtocolRecovery(RepairPolicy(), Path(tmp)/'repairs.jsonl')
                self.assertIsNone(recovery.repair_role(raw, 'bad', 'monitor', {}, validate_monitor,
                                                       'frame', 1, lambda state: self.fail('uncertifiable repair request')))
                self.assertEqual(recovery.calls, 0)

    def test_role_repair_transport_error_is_not_replayed_and_usage_stays_separate(self):
        model = Model()
        original = model.complete
        calls = []
        def complete(role, state, images):
            if role == 'converter':
                return Reply('```json\n{"obligations":["green"],"constraints":[]}', 100, 20)
            if role == 'repair':
                calls.append(role)
                raise TimeoutError('unknown provider delivery')
            return original(role, state, images)
        model.complete = complete
        with TemporaryDirectory() as tmp:
            result = run('green', Desktop(), model, trace=Trace(Path(tmp)/'case'), repair=RepairPolicy())
        self.assertEqual((result.status, len(calls), result.project_calls, result.repair_calls), ('model_error', 1, 1, 1))
        self.assertEqual(result.project_tokens, 120)
        self.assertIsNone(result.accounting()['assistance_tokens'])

    def test_action_and_role_repair_share_one_episode_budget(self):
        model = Model(['```python\npyautogui.click(100,100)', '```python\npyautogui.click(100,100)'])
        original = model.complete
        def complete(role, state, images):
            if role == 'converter':
                return Reply('```json\n{"obligations":["green"],"constraints":[]}', 100, 20)
            if role == 'repair':
                return Reply('{"obligations":["green"],"constraints":[]}', 70, 15)
            return original(role, state, images)
        model.complete = complete
        with TemporaryDirectory() as tmp:
            result = run('green', Desktop(), model, trace=Trace(Path(tmp)/'case'), repair=RepairPolicy(calls_per_episode=1))
        self.assertEqual(result.status, 'protocol_error')
        self.assertEqual((result.repair_calls, result.repaired_role_replies, result.actions), (1, 1, 0))


if __name__ == '__main__':
    unittest.main()
