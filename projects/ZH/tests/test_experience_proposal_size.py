"""Real parser and registry checks using synthetic, zero-cost model responses."""
import copy
import json
from pathlib import Path
import subprocess
import tempfile
import unittest

from test_collaboration_learning import learning, snapshot, candidate, config, FakeClient


def several_experiences(data):
    result = candidate(data)
    original = result['experiences'][0]
    # Distinct records are required by the native deduplicator. All eight have
    # independently checked citations to the same supplied synthetic observation.
    result['experiences'] = []
    for topic in ('authentication', 'navigation', 'selection', 'submission',
                  'search', 'pagination', 'confirmation', 'recovery'):
        record = copy.deepcopy(original)
        record['condition'] = f'A {topic} prerequisite has not been verified'
        record['lesson'] = f'Verify the {topic} prerequisite before repeating the route'
        record['signals'] = [topic, 'prerequisite']
        result['experiences'].append(record)
    return result


class ExperienceProposalSizeTests(unittest.TestCase):
    def cli(self, *args):
        result = subprocess.run(['node', str(learning.ROOT / 'cli.mjs'), *args],
                                check=True, capture_output=True, text=True, encoding='utf-8')
        return json.loads(result.stdout)

    def test_eight_experiences_reach_native_registry_with_every_citation_preserved(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            registry = directory / 'registry'
            before = self.cli('init', '--registry', str(registry))
            client = FakeClient(several_experiences)
            result = learning.learn_from_task(config(registry), directory, client, snapshot())
            self.assertEqual(result['status'], 'candidate_recorded')
            self.assertEqual(len(client.requests), 1)
            self.assertEqual(len(result['candidate']['experiences']), 8)
            self.assertTrue(result['candidate']['quarantined'])
            state = self.cli('status', '--registry', str(registry))
            self.assertEqual(state['active'], before['active'])
            for record in result['candidate']['experiences']:
                sources = state['experience_records'][record['id']]['sources']
                self.assertEqual(len(sources), 1)
                self.assertEqual(sources[0]['event_indices'], [1])
                self.assertEqual(sources[0]['task_id'], 'synthetic-task')
                self.assertEqual(sources[0]['outcome'], 'unknown')
            system = client.requests[0][1]['messages'][0]['content']
            self.assertNotIn('three proposed experiences', system)
            self.assertNotIn('experiences has 0..3', system)

    def test_invalid_later_citation_is_checked_before_registry_write(self):
        with tempfile.TemporaryDirectory() as folder:
            directory = Path(folder)
            registry = directory / 'registry'
            before = self.cli('init', '--registry', str(registry))

            def bad(data):
                result = several_experiences(data)
                result['experiences'][-1]['sources'][0]['event_indices'] = [9999]
                return result

            client = FakeClient(bad)
            with self.assertRaisesRegex(ValueError, 'not supplied'):
                learning.learn_from_task(config(registry), directory, client, snapshot())
            state = self.cli('status', '--registry', str(registry))
            self.assertEqual(state['active'], before['active'])
            self.assertEqual(len(state['versions']), 1)
            self.assertEqual(state['experience_records'], {})
            self.assertEqual(len(client.requests), 2)

    def test_list_shape_and_per_entry_text_limits_still_apply(self):
        state = snapshot()
        data = learning.build_learning_input(state, 'a' * 64, [], 80000)
        invalid = several_experiences(data)
        invalid['experiences'][-1]['condition'] = 'x' * 501
        errors = learning._protocol_diagnostics(json.dumps(invalid), data, state, 'node')
        self.assertTrue(any('experiences[7].condition' in error for error in errors))
        invalid['experiences'] = {}
        with self.assertRaisesRegex(ValueError, 'invalid collaboration learning response'):
            learning._parse_output(json.dumps(invalid))

    def test_hypothesis_selection_uses_whole_record_space_not_eight_note_quota(self):
        notes = [{'candidate_id': str(index), 'status': 'unvalidated_hypothesis',
                  'lesson': 'Inspect a repeated coordination observation',
                  'sources': [{'task_id': f'synthetic-{index}', 'event_indices': [1]}]}
                 for index in range(12)]
        context = {'hypotheses': notes}
        data = learning.build_learning_input(snapshot(), 'a' * 64, [], 20000, context)
        self.assertEqual(data['learning_context']['hypotheses'], notes)
        self.assertEqual(data['coverage']['collaboration_hypotheses_omitted'], 0)
        # A large individual note is omitted whole, leaving room for later notes.
        context['hypotheses'] = [dict(notes[0], lesson='x' * 20000), *notes]
        data = learning.build_learning_input(snapshot(), 'a' * 64, [], 20000, context)
        self.assertEqual(data['learning_context']['hypotheses'], notes)
        self.assertEqual(data['coverage']['collaboration_hypotheses_omitted'], 1)
        self.assertLessEqual(len(learning._bytes(data).decode('utf-8')), 20000)


if __name__ == '__main__':
    unittest.main()
