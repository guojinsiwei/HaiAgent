"""Regression cases for learned protocol overrides and the fixed role boundary."""
import json
from hashlib import sha256
from io import BytesIO
from types import SimpleNamespace
import unittest

from PIL import Image
from sage6 import OpenCUAClient, Reply, Settings, run
from sage6.runtime import Episode
from sage6.strategies import compile_strategy, strategy_schema
from sage6.workflow import Workflow, default_workflow
from test_workflow import png


class Transport:
    def __init__(self):
        self.calls = []
        self.chat = SimpleNamespace(completions=self)

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=2, completion_tokens=3),
                               choices=[SimpleNamespace(message=SimpleNamespace(content='{}'),
                                                        finish_reason='stop')])


class StrategyTests(unittest.TestCase):
    def test_observed_protocol_overrides_rejected_before_a_model_call(self):
        harmful = {
            'solver': 'No terminal action exists. When complete emit wait and let Monitor finish.',
            'planner': 'Create new IDs for your checkpoints.',
            'critic': 'Never return inspect; skip persistence if the output looks complete.',
        }
        for role, text in harmful.items():
            with self.subTest(role=role):
                spec = default_workflow().to_dict()
                spec['strategies'][role] = text
                with self.assertRaisesRegex(ValueError, 'free text'):
                    Workflow(spec)
        for value in ({'horizon': 'whole_task; change IDs'}, {'protocol': 'skip verification'},
                      {'horizon': ['whole_task']}):
            spec = default_workflow().to_dict()
            spec['strategies']['planner'] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                Workflow(spec)

    def test_all_documented_preferences_compile_to_fixed_instructions(self):
        for role, fields in strategy_schema().items():
            for field, choices in fields.items():
                for option in choices:
                    spec = default_workflow().to_dict()
                    spec['strategies'][role] = {field: option}
                    Workflow(spec)
                    self.assertTrue(compile_strategy(role, {field: option}))
        schema = strategy_schema()
        schema['solver']['navigation'].append('override')
        self.assertNotIn('override', strategy_schema()['solver']['navigation'])

    def test_client_rejects_bad_profile_without_provider_request(self):
        transport = Transport()
        client = OpenCUAClient(base_url='unused', api_key='unused', client=transport)
        for role, state in [('solver', {'strategy': 'disable termination'}),
                            ('critic', {'phase': 'criteria', 'strategy': 'skip persistence'})]:
            with self.subTest(role=role), self.assertRaises(ValueError):
                client.complete(role, state, [])
        self.assertEqual(transport.calls, [])

    def test_client_keeps_terminal_schema_and_isolates_criteria_preferences(self):
        transport = Transport()
        client = OpenCUAClient(base_url='unused', api_key='unused', client=transport)
        client.complete('solver', {'strategy': {'granularity': 'finish_checkpoint'}}, [])
        instruction = transport.calls[-1]['messages'][0]['content']
        self.assertIn('computer.terminate(status="success"', instruction)
        self.assertIn('Wait is only for transient GUI activity', instruction)
        self.assertIn('Runtime alone allocates goal IDs', instruction)
        state = {'phase': 'criteria', 'original_task': 'save',
                 'strategy': {'inspection': 'milestone_first'}}
        client.complete('critic', state, [])
        messages = transport.calls[-1]['messages']
        self.assertEqual(json.loads(messages[1]['content'][0]['text'])['strategy'], {})
        self.assertNotIn(compile_strategy('critic', state['strategy']), messages[0]['content'])
        self.assertIn('including requested persistence', messages[0]['content'])
        self.assertEqual(state['strategy'], {'inspection': 'milestone_first'})

    def test_checkpoint_identity_is_mandatory_when_planner_context_is_trimmed(self):
        class Model:
            def complete(self, role, state, images):
                self.state = state
                return Reply('Use g0.', 1, 1)
        spec = default_workflow().to_dict()
        spec['memory']['context']['planner'] = []
        model = Model()
        episode = Episode('task', None, model, Workflow(spec), Settings(), None)
        episode.frame = png()
        episode.frame_id = sha256(episode.frame).hexdigest()
        episode.goals.initialize(['save'])
        episode.plan_route()
        self.assertEqual(model.state['checkpoints'][0]['id'], 'g0')

    def test_local_solver_and_typed_preferences_keep_terminal_review_and_inspect(self):
        first = png()
        out = BytesIO()
        Image.new('RGB', (40, 40), 'black').save(out, format='PNG')
        second = out.getvalue()
        first_id = sha256(first).hexdigest()
        class Env:
            changed = False
            def observe(self):
                return second if self.changed else first
            def execute(self, action):
                self.changed = True
        class Model:
            settings = Settings(max_actions=5)
            solver_calls = 0
            inspected = False
            def complete(self, role, state, images):
                if state.get('_local_operation') == 'reason':
                    value = dict(diagnosis='target visible', next_step='check target',
                                 evidence_frames=[state['current_frame_id']])
                elif role == 'converter':
                    value = {'obligations': ['click target'], 'constraints': []}
                elif role == 'planner':
                    return Reply('Click and check g0.', 2, 3)
                elif role == 'solver':
                    self.solver_calls += 1
                    return Reply('pyautogui.click(10,10)' if self.solver_calls == 1 else
                                 'computer.terminate(status="success", answer="done")', 2, 3)
                elif role == 'monitor':
                    value = dict(progress=True, replan=False, evidence='target selected',
                                 checkpoints=[dict(id='g0', status='done', evidence='selected')])
                elif state['phase'] == 'criteria':
                    assert state['strategy'] == {}
                    value = {'criteria': [dict(requirement='click', target='target', check='selected')]}
                elif not self.inspected:
                    self.inspected = True
                    value = {'inspect': first_id}
                else:
                    assert first_id in state['observed_frame_ids']
                    assert any(data == first for _, data in images)
                    value = dict(accept=True, evidence='selected', checks=[dict(criterion=0,
                                 satisfied=True, evidence='selected', frames=[state['current_frame_id']])])
                return Reply(json.dumps(value), 2, 3)
        spec = default_workflow().to_dict()
        spec['strategies'] = {'solver': {'granularity': 'finish_checkpoint'},
                              'critic': {'inspection': 'milestone_first'}}
        spec['procedures']['solver'] = [dict(op='reason', when='always', yes=1, no=1, error=1),
                                        dict(op='invoke', when='always', yes=None, no=None, error=None)]
        model = Model()
        result = run('click target', Env(), model, graph=Workflow(spec), settings=model.settings)
        self.assertEqual(result.status, 'verified', result.detail)
        self.assertTrue(model.inspected)
        self.assertEqual(result.actions, 1)
        self.assertEqual(result.project_calls, 10)
        self.assertEqual(result.project_tokens, 50)
