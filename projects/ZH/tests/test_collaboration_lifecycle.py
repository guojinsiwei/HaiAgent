"""Runner lifecycle tests; synthetic environments and clients, no GUI/network."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'yz_source'))
if os.name == 'nt' and 'fcntl' not in sys.modules:
    shim = types.ModuleType('fcntl')
    def forbidden(*args, **kwargs):
        raise AssertionError('live accounting is outside lifecycle tests')
    shim.flock, shim.LOCK_EX, shim.LOCK_UN = forbidden, 2, 8
    sys.modules['fcntl'] = shim

from python.run_osworld import run_task
from python.task_lifecycle import finish_and_account
from python.runtime import ControllerBridge

IMAGE = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jZ/0AAAAASUVORK5CYII='


class Agent:
    max_steps = 1
    config = {}
    def __init__(self, actions=None, error=False):
        self.client = types.SimpleNamespace(spent=2.0, calls=[{}, {}])
        self.reasons, self.closed, self.error = [], 0, error
        self.actions = actions or ['action']
        self.system_prompt, self.stopped = '', None
    def predict(self, *args, **kwargs):
        if self.error:
            raise ValueError('synthetic solve error')
        return '', self.actions, {'suz_status': 'running'}
    def record_feedback(self, *args):
        pass
    def finish_task(self, reason):
        self.reasons.append(reason)
    def close(self):
        self.closed += 1
        self.client.spent += .25
        self.client.calls.append({'role': 'collaboration_learning', 'synthetic': True})


class Environment:
    def __init__(self, done=False):
        self.done, self.actions = done, []
    def reset(self, **kwargs):
        return {'screenshot': b'synthetic'}
    def step(self, action, **kwargs):
        self.actions.append(action)
        return {'screenshot': b'synthetic'}, 0, self.done, {}


class Gate:
    enabled = True
    def __init__(self, *args):
        pass
    def observe(self, env, obs, **kwargs):
        return obs
    def step(self, env, action, obs):
        return env.step(action)


class LifecycleTests(unittest.TestCase):
    def test_osworld_seals_before_grading_and_learns_after_grading(self):
        for done, actions, error, reason in [(True, ['action'], False, 'environment_done'),
                (False, ['action'], False, 'step_limit'), (False, ['DONE'], False, 'agent_sentinel'),
                (False, ['action'], True, 'runner_error')]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as folder:
                agent, env = Agent(actions, error), Environment(done)
                def grade(environment, seconds):
                    self.assertEqual(agent.reasons, [reason])
                    self.assertEqual(agent.closed, 0)
                    return .7
                with patch('python.run_osworld.ObservationGate', Gate), patch('python.run_osworld.guarded_evaluate', grade):
                    result = run_task(agent, env, {'id': 'synthetic', 'instruction': 'Inspect'}, folder)
                self.assertEqual(result['official_score'], .7)
                self.assertEqual(result['solving_accounted_cny'], 2)
                self.assertEqual(result['total_accounted_cny'], 2.25)
                self.assertEqual(result['model_requests'], 3)
                self.assertEqual(result['collaboration_learning_cny'], .25)
                self.assertEqual(result['collaboration_learning_requests'], 1)
                self.assertEqual(result, json.loads((Path(folder) / 'result.json').read_text()))
                self.assertEqual(agent.closed, 1)

    def test_legacy_agent_without_finalizer_still_closes(self):
        agent = types.SimpleNamespace(client=types.SimpleNamespace(spent=0, calls=[]), close=lambda: None)
        result = finish_and_account(agent, 'step_limit')
        self.assertEqual(result['total_accounted_cny'], 0)
        self.assertNotIn('finalization_error', result)

    def test_finish_task_uses_native_halt_without_faking_pending_observation(self):
        # Isolate optional vendor import; execute the real SUZAgent finish method and real Node bridge.
        official = types.SimpleNamespace(OpenCUAAgent=object, project_coordinate_to_absolute_scale=lambda *args: None)
        with patch('python.upstream.load_official', return_value=official):
            from python.suz_agent import SUZAgent
        with tempfile.TemporaryDirectory() as folder:
            bridge = ControllerBridge(folder, 'pending-synthetic', 'Inspect menu',
                {'structured_context': True, 'adaptive_recovery': True, 'active_verification': False})
            agent = SUZAgent.__new__(SUZAgent)
            agent.bridge, agent.stopped, agent.run_dir = bridge, None, Path(folder)
            try:
                bridge.call('observe', value={'base64': IMAGE})
                bridge.call('context', role='solver')
                bridge.call('propose', value={'actions': ['WAIT'], 'description': 'Synthetic pending action'})
                before = bridge.call('snapshot')
                self.assertIsNotNone(before['pendingAction'])
                first = agent.finish_task('environment_done')
                second = agent.finish_task('environment_done')
                after = bridge.call('snapshot')
                self.assertEqual(first, second)
                self.assertEqual(before['pendingAction'], after['pendingAction'])
                self.assertEqual(before['evidence'], after['evidence'])
                self.assertEqual(before['transitions'], after['transitions'])
                self.assertEqual(after['halted'], 'runner_environment_done')
                self.assertEqual(sum(row['type'] == 'halt' for row in after['events']), 1)
                # Even with a grading file present, close passes only the controller
                # snapshot to the learner; the grader result is never an argument.
                (Path(folder) / 'result.json').write_text(json.dumps({'official_score': 'PRIVATE-GRADER-RESULT'}))
                agent.config = {'collaboration_learning': {'enabled': True}}
                agent.client, agent.node = object(), 'node'
                with patch('python.suz_agent.learn_from_task', return_value={'status': 'synthetic'}) as learner:
                    agent.close()
                learned_snapshot = learner.call_args.args[3]
                self.assertNotIn('PRIVATE-GRADER-RESULT', json.dumps(learned_snapshot))
                self.assertNotIn('official_score', learned_snapshot)
            finally:
                bridge.close()

    def test_web_worker_endings_account_post_close_and_stop_environment_done(self):
        for done, reason in [(True, 'environment_done'), (False, 'step_limit')]:
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as folder:
                base = Path(folder); campaign = base / 'campaign'; output = base / 'output'
                campaign.mkdir(); output.mkdir(); (base / 'secret').mkdir()
                (campaign / 'grader-ready.json').write_text('{}')
                (campaign / 'model-config.json').write_text('{}')
                (output / 'agent-input.json').write_text(json.dumps({'task_id': 1, 'intent': 'Inspect'}))
                (base / 'secret/api-key').write_text('synthetic-unused')
                agent, env = Agent(['first', 'second']), Environment(done)
                env.page = types.SimpleNamespace(bring_to_front=lambda: None)
                env.transport_preflight = lambda: {}
                env.get_screenshot = lambda: b'synthetic'
                boundaries = []
                def close_environment():
                    self.assertEqual(agent.closed, 0)
                    boundaries.append('environment_closed')
                env.close = close_environment
                fake_modules = {'environments': types.SimpleNamespace(WebEnvironment=object),
                    'action_bridge': types.SimpleNamespace(DesktopActions=object),
                    'runtime_preflight': types.SimpleNamespace(verify_runtime=lambda path: None)}
                prior_path = list(sys.path)
                try:
                    with patch.dict(sys.modules, fake_modules):
                        spec = importlib.util.spec_from_file_location('synthetic_web_worker',
                            ROOT / 'yz_source/integrations/webarena_verified/web_worker.py')
                        worker = importlib.util.module_from_spec(spec); spec.loader.exec_module(worker)
                    def mapped_path(value):
                        value = str(value)
                        return base / value.lstrip('/') if value.startswith('/') else Path(value)
                    def capture_evidence(value):
                        self.assertEqual(agent.reasons, [reason])
                        self.assertEqual(agent.closed, 0)
                        boundaries.append('evidence_captured')
                    modules = {'python.suz_agent': types.SimpleNamespace(SUZAgent=lambda *args, **kwargs: agent),
                        'python.gui_sync': types.SimpleNamespace(ObservationGate=Gate, agent_observation=lambda x: x),
                        'browser_evidence': types.SimpleNamespace(finalize_browser=capture_evidence)}
                    with patch.dict(sys.modules, modules), patch.dict(os.environ, {}, clear=False), \
                            patch.object(worker, 'Path', mapped_path), patch.object(worker, 'VerifiedBrowser', lambda *args: env), \
                            patch.object(worker.time, 'sleep', lambda seconds: None), patch.object(sys, 'argv', ['worker']):
                        worker.main()
                    result = json.loads((output / 'execution.json').read_text())
                    self.assertEqual(agent.reasons, [reason])
                    self.assertEqual(agent.closed, 1)
                    self.assertEqual(result['accounted_cny'], 2.25)
                    self.assertEqual(result['model_requests'], 3)
                    self.assertEqual(result['collaboration_learning_cny'], .25)
                    self.assertEqual(len(env.actions), 1 if done else 2)
                    self.assertEqual(boundaries, ['evidence_captured', 'environment_closed'])
                finally:
                    sys.path[:] = prior_path


if __name__ == '__main__':
    unittest.main()
