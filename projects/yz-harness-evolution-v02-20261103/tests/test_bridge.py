"""Real Python -> Node bridge, no model calls or accounting locks."""
import base64
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'yz_source'))
if os.name == 'nt':
    # Linux lock support is unrelated to this non-billing bridge test. Fail if used.
    module = types.ModuleType('fcntl')
    module.LOCK_EX, module.LOCK_NB, module.LOCK_UN = 2, 4, 8
    def forbidden(*args, **kwargs):
        raise AssertionError('This test cannot simulate Linux billing locks')
    module.flock = forbidden
    sys.modules['fcntl'] = module
from python.runtime import ControllerBridge

class EvolutionBridgeTests(unittest.TestCase):
    def test_actual_bridge_transmits_policy_and_captures_pre_overlay_state(self):
        directory = ROOT / '.test-tmp'
        directory.mkdir(exist_ok=True)
        policy = {'schema_version': 2, 'kind': 'defer_observed_progress_review',
                  'max_deferrals': 1, 'scope': {'benchmarks': ['osworld']}}
        with tempfile.TemporaryDirectory(dir=directory) as run:
            bridge = ControllerBridge(run, 'bridge-test', 'Inspect document', {
                'evolution_policy': policy, 'evolution_mode': 'shadow',
                'benchmark': 'osworld', 'capture_evolution_cuts': True})
            try:
                bridge.call('observe', value={'base64': 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='})
                state = bridge.call('snapshot')
                self.assertEqual(state['harnessEvolution']['mode'], 'shadow')
                self.assertEqual(state['harnessEvolution']['benchmark'], 'osworld')
                cut = json.loads(next((Path(run) / 'schedule-cuts').glob('*.json')).read_text())
                self.assertEqual(cut['config']['evolutionPolicy'], policy)
                self.assertEqual(len(cut['runtime_source_sha256']), 64)
                self.assertNotIn('evolution_schedule_decision', [e['type'] for e in cut['state']['events']])
                self.assertTrue((Path(run) / 'frames' / 'F0.png').exists())
                self.assertFalse((Path(run) / 'cost-ledger.jsonl').exists())
            finally:
                bridge.close()

if __name__ == '__main__':
    unittest.main(verbosity=2)
