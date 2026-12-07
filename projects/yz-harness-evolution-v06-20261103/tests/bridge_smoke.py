"""Real Python -> Node RPC, synthetic task only; no GUI or model calls."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'yz_source'))
TEMP = ROOT / '.test-tmp'
TEMP.mkdir(exist_ok=True)
if os.name == 'nt':
    shim = types.ModuleType('fcntl')
    def forbidden(*args, **kwargs):
        raise AssertionError('no live accounting in bridge test')
    shim.flock, shim.LOCK_EX, shim.LOCK_UN = forbidden, 2, 8
    sys.modules['fcntl'] = shim
from python.runtime import ControllerBridge
from python.collaboration_config import resolve_collaboration_config
from python.recovery import normalize_role_value

IMAGE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='

def cli(*args):
    return json.loads(subprocess.run(['node', str(ROOT / 'cli.mjs'), *args], check=True,
                                    capture_output=True, text=True, encoding='utf-8').stdout)

class CollaborationBridge(unittest.TestCase):
    def test_resolve_active_at_task_start_and_pin_at_real_node_bridge(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            directory = Path(tmp)
            state = cli('init', '--registry', str(directory / 'registry'))
            original = {'structured_context': True, 'adaptive_recovery': True,
                        'active_verification': False, 'route_feedback': False,
                        'collaboration_source_sha256': state['runtime_sha256'],
                        'collaboration_registry': {'directory': str(directory / 'registry'), 'mode': 'enforce'}}
            for name in ('first', 'second'):
                run = directory / name
                cfg = resolve_collaboration_config(original, run)
                self.assertNotIn('collaboration_evolution', original)
                self.assertEqual(cfg['collaboration_evolution']['version_id'], state['versions'][state['active']]['policy_id'])
                bridge = ControllerBridge(run, name, 'Save the report document', cfg)
                try:
                    before = bridge.call('snapshot')
                    self.assertEqual(before['collaborationEvolution'], cfg['collaboration_evolution'])
                    self.assertEqual(before['evidence'], {})
                    self.assertEqual(before['memory']['items'], [])
                    bridge.call('observe', value={'base64': IMAGE})
                    bridge.call('context', role='solver')
                    bridge.call('halt', reason='synthetic fixture finished')
                    persisted = json.loads((run / 'controller.json').read_text(encoding='utf-8'))
                    self.assertEqual(persisted['collaborationEvolution'], cfg['collaboration_evolution'])
                finally:
                    bridge.close()
                audit = json.loads((run / 'collaboration-config.json').read_text(encoding='utf-8'))
                self.assertEqual(audit['registry_version_id'], state['active'])

    def test_source_drift_is_rejected_before_task_or_model_call(self):
        with tempfile.TemporaryDirectory(dir=TEMP) as tmp:
            state = cli('init', '--registry', str(Path(tmp) / 'registry'))
            cfg = {'structured_context': True, 'adaptive_recovery': True,
                   'collaboration_source_sha256': 'f' * 64,
                   'collaboration_registry': {'directory': str(Path(tmp) / 'registry'), 'mode': 'shadow'}}
            with self.assertRaisesRegex(ValueError, 'source changed'):
                resolve_collaboration_config(cfg, Path(tmp) / 'run')
            self.assertFalse((Path(tmp) / 'run' / 'controller.json').exists())

    def test_role_normalizer_preserves_handoff_decisions_and_source_refs(self):
        review = [{'experience_id': 'a' * 64, 'decision': 'recheck', 'reason': 'condition still unknown',
                   'handoff': 'inspect current save state', 'evidence_ids': ['E1']}]
        for role in ('planner', 'monitor'):
            answer = {'collaboration_review': copy.deepcopy(review)}
            self.assertEqual(normalize_role_value(role, None, answer)['collaboration_review'], review)

if __name__ == '__main__':
    unittest.main(verbosity=2)
