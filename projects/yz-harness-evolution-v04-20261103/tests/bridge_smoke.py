"""Actual Python -> Node RPC smoke; synthetic inputs, no model or GUI action."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
TEMP = ROOT / '.test-tmp'
TEMP.mkdir(exist_ok=True)
sys.path.insert(0, str(ROOT / 'yz_source'))

# Linux production budgeting imports fcntl. Allow imports on Windows only;
# any attempt to enter real locking/accounting fails this smoke test.
if os.name == 'nt':
    shim = types.ModuleType('fcntl')
    def forbidden(*args, **kwargs):
        raise AssertionError('accounting/transport locking is outside this bridge smoke')
    shim.flock = forbidden
    shim.LOCK_EX = 2
    shim.LOCK_UN = 8
    sys.modules['fcntl'] = shim

from python.runtime import ControllerBridge

IMAGE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='
INSTRUCTION = 'Save the report document in the editor'
POLICY = {'schema_version': 1, 'memory': 'condition_relevance', 'information': 'route_relevance'}
POLICY_ID = hashlib.sha256(json.dumps(POLICY, separators=(',', ':')).encode()).hexdigest()

def configuration(mode=None):
    result = {'structured_context': True, 'adaptive_recovery': True,
              'active_verification': False, 'route_feedback': False}
    if mode:
        result['harness_evolution'] = {
            'schema_version': 1, 'mode': mode,
            'policy_id': POLICY_ID, 'policy': copy.deepcopy(POLICY)}
    return result

def populate(bridge):
    bridge.call('observe', value={'base64': IMAGE})
    bridge.call('context', role='planner')
    bridge.call('apply', role='planner', value={
        'task_model': {'problem': INSTRUCTION, 'environment': 'editor', 'unknowns': []},
        'new_routes': [{'id': 'N1', 'hypothesis': INSTRUCTION,
                       'mechanism': 'Inspect report save menu', 'target': 'editor',
                       'steps': ['inspect save menu', 'check filename'],
                       'progress_signal': 'report filename visible',
                       'abandon_when': 'dialog blocked', 'evidence_ids': []}],
        'evaluations': [{'route_id': 'N1', 'suitability': .9, 'disposition': 'retain',
                         'reason': 'inspect report', 'evidence_ids': []}],
        'evidence_ids': [], 'reason': 'report editor visible'})
    bridge.call('propose', value={'actions': ['pyautogui.click(20,20)'],
                                 'description': 'Inspect report document editor'})
    # This is an explicitly synthetic observation; no GUI action is executed.
    bridge.call('observe', value={'base64': IMAGE,
                                 'receipt': {'status': 'unknown', 'publicMessage': 'Synthetic observation'}})
    bridge.call('context', role='monitor')
    bridge.call('apply', role='monitor', value={
        'verdict': 'uncertain', 'reason': 'Report persistence unverified', 'evidence_ids': ['E1'],
        'latest_action': {'evidence_id': 'E1', 'outcome': 'uncertain',
                          'reason': 'No persistence evidence'},
        'memories': [{'kind': 'finding', 'conclusion': 'Report editor has a save menu',
                      'condition': 'Only when the report editor is visible',
                      'operation': 'Inspect report', 'next_step': 'Inspect save menu',
                      'evidence_ids': ['E1']}]})


class HarnessBridge(unittest.TestCase):
    def test_modes_and_config_reach_real_node_snapshot(self):
        schedules = []
        for mode in (None, 'shadow', 'enforce'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory(prefix='bridge-', dir=TEMP) as folder:
                cfg = configuration(mode)
                bridge = ControllerBridge(folder, 'bridge-config', INSTRUCTION, cfg)
                try:
                    state = bridge.call('snapshot')
                    schedules.append(bridge.call('schedule'))
                    if mode:
                        self.assertEqual(state['harnessEvolution'], cfg['harness_evolution'])
                        persisted = json.loads((Path(folder) / 'controller.json').read_text())
                        self.assertEqual(persisted['harnessEvolution'], cfg['harness_evolution'])
                    else:
                        self.assertNotIn('harnessEvolution', state)
                finally:
                    bridge.close()
        self.assertEqual(schedules[0], schedules[1])
        self.assertEqual(schedules[0], schedules[2])

    def test_unsupported_schema_rejected_by_real_node(self):
        cfg = configuration('enforce')
        cfg['harness_evolution']['schema_version'] = 999
        with tempfile.TemporaryDirectory(prefix='bridge-invalid-', dir=TEMP) as folder:
            with self.assertRaisesRegex(ValueError, 'invalid harness evolution configuration'):
                ControllerBridge(folder, 'bridge-invalid', INSTRUCTION, cfg)
            self.assertFalse((Path(folder) / 'controller.json').exists())

    def test_new_task_inherits_policy_without_memories_or_evidence(self):
        cfg = configuration('enforce')
        with tempfile.TemporaryDirectory(prefix='bridge-first-', dir=TEMP) as folder:
            first = ControllerBridge(folder, 'bridge-first', INSTRUCTION, cfg)
            try:
                populate(first)
                previous = first.call('snapshot')
                self.assertTrue(previous['memory']['items'])
                self.assertIn('E1', previous['evidence'])
            finally:
                first.close()
        with tempfile.TemporaryDirectory(prefix='bridge-next-', dir=TEMP) as folder:
            second = ControllerBridge(folder, 'bridge-next', INSTRUCTION, cfg)
            try:
                current = second.call('snapshot')
                self.assertEqual(current['harnessEvolution'], previous['harnessEvolution'])
                self.assertEqual(current['memory']['items'], [])
                self.assertEqual(current['evidence'], {})
                self.assertEqual(current['memoryOutcomes'], [])
                self.assertEqual(current['transitions'], [])
                self.assertEqual(current['frames'], [])
                self.assertFalse(any(event['type'] == 'harness_evolution_feedback'
                                     for event in current['events']))
            finally:
                second.close()


if __name__ == '__main__':
    unittest.main(verbosity=2)
