"""Execute unmodified production runner with explicitly synthetic environment IO."""
import io
import hashlib
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'yz_source'))
from python.run_osworld import run_task

image_buffer = io.BytesIO()
Image.new('RGB', (16, 16), 'white').save(image_buffer, format='PNG')
PNG = image_buffer.getvalue()

class ControlledEnvironment:
    def __init__(self, info):
        self.info = info
        self.actions = []
    def reset(self, task_config):
        return {'screenshot': PNG}
    def step(self, action, pause=0):
        self.actions.append(action)
        return {'screenshot': PNG}, 0, False, self.info

class SpyAgent:
    config = {'gui_sync': {'enabled': False}}
    max_steps = 2
    def __init__(self):
        self.receipts = []
        self.client = SimpleNamespace(spent=0, calls=[])
        self.closed = False
    def predict(self, instruction, obs, step_idx):
        if step_idx == 0:
            return 'Synthetic injected action', ['pyautogui.click(1, 1)'], {'suz_status': 'running'}
        return 'Synthetic injected end', ['DONE'], {'suz_status': 'solver_declared_done'}
    def record_feedback(self, status, public_message):
        self.receipts.append({'status': status, 'public_message': public_message})
    def close(self):
        self.closed = True

def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=False)
    rows = []
    for label, info in [('reported_success', {'success': True}), ('reported_failure', {'success': False, 'error': 'synthetic'}), ('no_info', {})]:
        folder = out / label
        folder.mkdir()
        env, agent = ControlledEnvironment(info), SpyAgent()
        with patch('python.run_osworld.guarded_evaluate', return_value=None):
            result = run_task(agent, env, {'id': 'synthetic-'+label, 'instruction': 'Synthetic adapter probe'}, folder)
        assert result['error'] is None, result
        assert agent.closed and len(agent.receipts) == 1
        assert agent.receipts[0]['status'] == 'unknown'
        rows.append({'label': label, 'synthetic': True, 'environment_info': info, 'agent_receipts': agent.receipts,
                     'executed_batches': result['executed_batches'], 'official_evaluation_performed': False})
    source = ROOT / 'yz_source/python/run_osworld.py'
    report = {'kind': 'production_runner_wiring_probe', 'synthetic_inputs': True,
              'runner_sha256': hashlib.sha256(source.read_bytes()).hexdigest(), 'rows': rows,
              'model_calls': 0, 'real_gui_actions': 0, 'all_receipts_unknown': True}
    (out / 'result.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'cases': len(rows), 'all_receipts_unknown': True}))

if __name__ == '__main__':
    main()
