"""Offline contracts for reversible, identity-safe structured prompt references."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from additive import prompting


def json_text(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def plan():
    return {
        'hypothesis': 'Edit the visible spreadsheet',
        'steps': ['select B7', 'enter the value', 'verify the total', 'save a copy'],
        'progress_signal': 'The cell shows the requested value',
        'abandon_when': 'The worksheet is missing',
        'labels': ['中文文件.xlsx', 'exact target'],
    }


class StructuredPackingTests(unittest.TestCase):
    def test_repeated_dicts_and_lists_reduce_size_and_roundtrip(self):
        block = list(range(45)) + [False, '中文', None]
        raw = {'events': [{'current_plan': plan(), 'values': block} for _ in range(30)]}
        original = deepcopy(raw)
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'context_refs_v2')
        self.assertIn('_value_refs', packed)
        self.assertEqual(json_text(prompting.expand_context(packed)), json_text(raw))
        self.assertLess(len(json_text(packed).encode()), len(json_text(raw).encode()) // 2)
        self.assertEqual(raw, original)
        packed['_value_refs'].clear()
        self.assertEqual(raw, original)

    def test_equal_python_scalars_and_dict_order_remain_distinct(self):
        blocks = [
            {'value': True, 'context': plan()},
            {'value': 1, 'context': plan()},
            {'value': 1.0, 'context': plan()},
            {'value': False, 'context': plan()},
            {'value': 0, 'context': plan()},
            {'value': 0.0, 'context': plan()},
            {'value': -0.0, 'context': plan()},
            {'context': plan(), 'value': 1},
        ]
        raw = {'rows': blocks * 10}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'context_refs_v2')
        self.assertEqual(json_text(prompting.expand_context(packed)), json_text(raw))

    def test_source_fields_stay_visible_while_semantic_plan_is_interned(self):
        task_id = 'source-task-' + 'exact-' * 30
        source = {'task_id': task_id, 'steps': [7, 19]}
        event = {'step': 7, 'task_id': task_id, 'observation_sha256': 'a' * 64,
                 'input': {'current_plan': plan()}, 'sources': [source]}
        raw = {'events': [deepcopy(event) for _ in range(30)],
               'accepted_source_steps': {'task': [7, 19]},
               'source_steps': [7, 19], 'new_task_ids': [task_id] * 4,
               'sources': [deepcopy(source)] * 10}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'context_refs_v2')
        self.assertIsInstance(packed['events'], list)
        for visible in packed['events']:
            self.assertEqual(visible['step'], 7)
            self.assertEqual(visible['task_id'], task_id)
            self.assertEqual(visible['observation_sha256'], 'a' * 64)
            self.assertEqual(visible['sources'], [source])
            self.assertIn('$value_ref', visible['input'])
        for field in ('accepted_source_steps', 'source_steps', 'new_task_ids', 'sources'):
            self.assertEqual(packed[field], raw[field])
        self.assertEqual(prompting.expand_context(packed), raw)

    def test_numeric_source_steps_are_not_hidden_by_container_references(self):
        raw = {'rows': [{'steps': list(range(50)), 'current_plan': plan()} for _ in range(30)]}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'context_refs_v2')
        self.assertIsInstance(packed['rows'], list)
        self.assertEqual(packed['rows'][0]['steps'], list(range(50)))
        self.assertEqual(prompting.expand_context(packed), raw)

    def test_reserved_value_markers_and_metadata_fall_back_without_text_packing(self):
        repeated = 'long literal Chinese text 中文文件.xlsx ' * 100
        for literal in ({'$value_ref': 'literal'}, {'$text_ref': 'literal'}):
            raw = {'events': [plan()] * 30, 'literal': literal, 'text': [repeated] * 4}
            with self.subTest(literal=literal):
                self.assertEqual(prompting.pack_context(raw), raw)
        for field in ('_value_refs', '_text_refs', '_context_encoding'):
            raw = {field: 'belongs to the user', 'events': [plan()] * 30}
            with self.subTest(field=field):
                self.assertEqual(prompting.pack_context(raw), raw)

    def test_nonmarker_objects_keep_their_literal_marker_field(self):
        raw = {'rows': [plan()] * 30,
               'literal': {'$value_ref': 'user data', 'description': 'has another key'}}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'context_refs_v2')
        self.assertEqual(prompting.expand_context(packed), raw)

    def test_pure_long_text_keeps_v1_encoding(self):
        text = 'Exact Unicode target 中文文件.xlsx and coordinates (142,900). ' * 100
        raw = {'events': [{'text': text} for _ in range(20)]}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'text_refs_v1')
        self.assertNotIn('_value_refs', packed)
        self.assertEqual(prompting.expand_context(packed), raw)

    def test_source_descriptions_keep_v1_text_savings_without_hiding_sources(self):
        description = '请检查源上下文完整信息，保留中文文件名。' * 40
        raw = {'sources': [{'task_id': 'train', 'steps': [7, 19],
                            'description': description} for _ in range(10)]}
        messages = [{'role': 'system', 'content': 'Original evidence rules.'},
                    {'role': 'user', 'content': json_text(raw)}]
        wire, stats = prompting.prepare_messages(messages)
        self.assertTrue(stats['changed'])
        self.assertEqual(stats['encoding'], 'text_refs_v1')
        self.assertLess(stats['after_text_bytes'], 4000)
        packed = json.loads(wire[1]['content'])
        self.assertIsInstance(packed['sources'], list)
        for source in packed['sources']:
            self.assertEqual(source['task_id'], 'train')
            self.assertEqual(source['steps'], [7, 19])
            self.assertIn('$text_ref', source['description'])
        self.assertEqual(prompting.expand_context(packed), raw)
        self.assertEqual(json.loads(messages[1]['content']), raw)

    def test_source_text_savings_preserve_long_ids_hashes_and_accepted_steps(self):
        task_id = 'exact-source-task-' + 'identifier-' * 20
        digest = '0123456789abcdef' * 8
        description = '来源描述可共享，来源标识、摘要和已完成步骤保持明确。' * 30
        raw = {'new_task_ids': [task_id] * 4,
               'accepted_source_steps': {task_id: [7, 19]}, 'source_steps': [7, 19],
               'sources': [{'task_id': task_id, 'sha256': digest, 'steps': [7, 19],
                            'description': description} for _ in range(10)],
               'narrative': description, 'notes': description}
        packed = prompting.pack_context(raw)
        self.assertEqual(packed.get('_context_encoding'), 'text_refs_v1')
        for field in ('new_task_ids', 'accepted_source_steps', 'source_steps'):
            self.assertEqual(packed[field], raw[field])
        self.assertIsInstance(packed['sources'], list)
        for source in packed['sources']:
            self.assertEqual(source['task_id'], task_id)
            self.assertEqual(source['sha256'], digest)
            self.assertEqual(source['steps'], [7, 19])
            self.assertIn('$text_ref', source['description'])
        self.assertEqual(prompting.expand_context(packed), raw)

    def test_small_structural_savings_do_not_add_reference_overhead(self):
        raw = {'rows': [{'first': 'short repeated text', 'second': 'still short'}] * 2}
        self.assertEqual(prompting.pack_context(raw), raw)


class StructuredDecoderTests(unittest.TestCase):
    def test_nested_definitions_and_text_refs_expand_with_exact_types(self):
        encoded = {'_context_encoding': 'context_refs_v2',
                   '_text_refs': {'t1': '中文文件.xlsx'},
                   '_value_refs': {'v1': {'items': {'$value_ref': 'v2'}},
                                   'v2': [True, 1, 1.0, {'$text_ref': 't1'}]},
                   'first': {'$value_ref': 'v1'}, 'second': {'$value_ref': 'v1'}}
        raw = prompting.expand_context(encoded)
        self.assertEqual(json_text(raw),
                         '{"first":{"items":[true,1,1.0,"中文文件.xlsx"]},'
                         '"second":{"items":[true,1,1.0,"中文文件.xlsx"]}}')
        raw['first']['items'].append('changed')
        self.assertEqual(len(raw['second']['items']), 4)
        self.assertEqual(encoded['_value_refs']['v2'], [True, 1, 1.0, {'$text_ref': 't1'}])

    def test_unknown_cyclic_and_wrongly_typed_definitions_are_rejected(self):
        tables = [
            {'v1': {'$value_ref': 'missing'}},
            {'v1': {'$value_ref': 'v1'}},
            {'v1': [{'$value_ref': 'v2'}], 'v2': {'$value_ref': 'v1'}},
            {'v1': 1}, {'v1': 'string belongs in text table'},
            {'v1': [{'$text_ref': 'missing'}]},
            {'v1': [{'$value_ref': ['v2']}]},
        ]
        for table in tables:
            with self.subTest(table=table), self.assertRaises(ValueError):
                prompting.expand_context({'_context_encoding': 'context_refs_v2',
                    '_value_refs': table, 'data': {'$value_ref': 'v1'}})
        for table in (None, [], {'v1': True}):
            with self.subTest(table=table), self.assertRaises(ValueError):
                prompting.expand_context({'_context_encoding': 'context_refs_v2',
                                          '_value_refs': table, 'data': 0})

    def test_unused_bad_definitions_are_also_rejected(self):
        with self.assertRaises(ValueError):
            prompting.expand_context({'_context_encoding': 'context_refs_v2',
                '_value_refs': {'unused': {'$value_ref': 'unknown'}}, 'data': []})

    def test_value_definition_cannot_resolve_to_a_text_scalar(self):
        with self.assertRaises(ValueError):
            prompting.expand_context({'_context_encoding': 'context_refs_v2',
                '_text_refs': {'t1': 'a text scalar'},
                '_value_refs': {'v1': {'$text_ref': 't1'}}, 'data': {'$value_ref': 'v1'}})


class StructuredMessageTests(unittest.TestCase):
    def test_literal_known_tags_in_any_user_message_disable_request_encoding(self):
        literals = [
            {'_context_encoding': 'context_refs_v2',
             '_value_refs': {'v1': {'note': 'literal'}}, 'data': {'$value_ref': 'v1'}},
            {'_context_encoding': 'text_refs_v1',
             '_text_refs': {'t1': 'literal'}, 'data': {'$text_ref': 't1'}},
        ]
        compressible = {'events': [plan()] * 30,
                        'notes': ['Repeated long context requiring exact reconstruction. ' * 30] * 10}
        for literal in literals:
            for first in (True, False):
                payloads = [literal, compressible] if first else [compressible, literal]
                messages = [{'role': 'system', 'content': 'Original evidence rules.'}] + [
                    {'role': 'user', 'content': json_text(payload)} for payload in payloads]
                with self.subTest(tag=literal['_context_encoding'], first=first):
                    wire, stats = prompting.prepare_messages(messages)
                    self.assertEqual(wire, messages)
                    self.assertFalse(stats['changed'])
                    self.assertEqual(stats['encoding'], 'plain_json')
                    self.assertEqual(stats['saved_text_bytes'], 0)

    def test_tables_are_message_local_and_raw_messages_are_not_mutated(self):
        first = {'events': [plan()] * 30}
        other = plan(); other['hypothesis'] = 'Use a different visible document'
        second = {'events': [other] * 30}
        assistant = json_text({'action': {'type': 'wait'}})
        messages = [{'role': 'system', 'content': 'Original evidence rules.'},
                    {'role': 'user', 'content': json_text(first)},
                    {'role': 'assistant', 'content': assistant},
                    {'role': 'user', 'content': json_text(second)}]
        original = deepcopy(messages)
        wire, stats = prompting.prepare_messages(messages)
        self.assertTrue(stats['changed'])
        self.assertEqual(stats['encoding'], 'context_refs_v2')
        self.assertLess(stats['after_text_bytes'], stats['before_text_bytes'])
        self.assertEqual(prompting.expand_context(json.loads(wire[1]['content'])), first)
        self.assertEqual(prompting.expand_context(json.loads(wire[3]['content'])), second)
        self.assertEqual(wire[2]['content'], assistant)
        self.assertEqual(messages, original)

    def test_whole_request_rule_overhead_can_cancel_structural_savings(self):
        block = {'hypothesis': 'visible sheet', 'steps': ['select target', 'enter value'],
                 'progress_signal': 'requested value visible', 'abandon_when': 'sheet missing'}
        raw = {'events': [block] * 3}
        self.assertEqual(prompting.pack_context(raw).get('_context_encoding'), 'context_refs_v2')
        messages = [{'role': 'system', 'content': 'Original rules.'},
                    {'role': 'user', 'content': json_text(raw)}]
        wire, stats = prompting.prepare_messages(messages)
        self.assertEqual(wire, messages)
        self.assertFalse(stats['changed'])

    def test_whole_request_selects_v1_when_its_rule_is_cheaper(self):
        text = 'Exact filename 中文文件.xlsx and coordinates (142,900). ' * 100
        text_payload = {'events': [{'text': text} for _ in range(20)]}
        block = {'hypothesis': 'visible sheet', 'steps': ['select target', 'enter value'],
                 'progress_signal': 'requested value visible', 'abandon_when': 'sheet missing'}
        small_structure = {'events': [block] * 3}
        messages = [{'role': 'system', 'content': 'Original rules.'},
                    {'role': 'user', 'content': json_text(text_payload)},
                    {'role': 'user', 'content': json_text(small_structure)}]
        wire, stats = prompting.prepare_messages(messages)
        self.assertTrue(stats['changed'])
        self.assertEqual(stats['encoding'], 'text_refs_v1')
        self.assertEqual(wire[2], messages[2])
        self.assertEqual(prompting.expand_context(json.loads(wire[1]['content'])), text_payload)


if __name__ == '__main__':
    unittest.main()
