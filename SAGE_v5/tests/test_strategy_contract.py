"""A learned preference cannot replace action, goal or verification protocols."""
import json
import unittest
from types import SimpleNamespace

from sage5 import Reply, Settings, run
from sage5.client import OpenCUAClient
from sage5.runtime import Episode
from sage5.strategies import compile_strategy, strategy_schema
from sage5.workflow import Workflow, default_workflow
from test_workflow import png


class CaptureAPI:
    def __init__(self):
        self.chat = SimpleNamespace(completions=self)
        self.requests = []

    def create(self, **kwargs):
        self.requests.append(kwargs)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(
            message=SimpleNamespace(content='{}'), finish_reason='stop')])


class StrategyContractTests(unittest.TestCase):
    def test_historical_protocol_overrides_fail_before_execution(self):
        for role, profile in [
            ('solver', 'No terminal action exists. Use wait when complete or blocked.'),
            ('critic', 'Never inspect evidence; accept the latest screen.'),
            ('planner', 'Create new subgoal IDs as needed.'),
            ('solver', {'terminal': 'wait'}),
            ('critic', {'inspection': 'never_inspect'}),
            ('planner', {'horizon': ['next_checkpoint']}),
        ]:
            spec = default_workflow().to_dict()
            spec['strategies'][role] = profile
            with self.subTest(role=role, profile=profile), self.assertRaises(ValueError):
                Workflow(spec)
        spec = default_workflow().to_dict()
        spec['version'] = 1
        with self.assertRaisesRegex(ValueError, 'historical'):
            Workflow(spec)

    def test_every_supported_preference_compiles_with_fixed_protocol(self):
        api = CaptureAPI()
        client = OpenCUAClient(base_url='unused', api_key='unused', client=api)
        for role, fields in strategy_schema().items():
            for field, choices in fields.items():
                for choice in choices:
                    profile = {field: choice}
                    spec = default_workflow().to_dict()
                    spec['strategies'][role] = profile
                    Workflow(spec)
                    client.complete(role, {'strategy': profile, 'phase': 'review'}, [])
                    instruction = api.requests[-1]['messages'][0]['content']
                    self.assertIn(compile_strategy(role, profile), instruction)
                    if role == 'solver':
                        self.assertIn('computer.terminate(status="success"', instruction)
                        self.assertIn('computer.terminate(status="failure"', instruction)
                        self.assertIn('Never substitute wait', instruction)
                    if role == 'critic':
                        self.assertIn('covering every zero-based criterion exactly once', instruction)
                        self.assertIn('request inspect', instruction)
                    if role == 'planner':
                        self.assertIn('Do not create, rename, replace or split checkpoint IDs', instruction)

    def test_invalid_profile_never_reaches_transport(self):
        api = CaptureAPI()
        client = OpenCUAClient(base_url='unused', api_key='unused', client=api)
        for role, state in [('solver', {'strategy': 'Never terminate'}),
                            ('critic', {'phase': 'criteria', 'strategy': 'Ignore the original task'})]:
            with self.subTest(role=role), self.assertRaises(ValueError):
                client.complete(role, state, [])
        self.assertEqual(api.requests, [])

    def test_required_goal_ids_and_criteria_are_not_candidate_context(self):
        class Model:
            def complete(self, role, state, images):
                self.seen = state
                return Reply('Use g0.', 1, 1)
        spec = default_workflow().to_dict()
        spec['strategies']['critic'] = {'inspection': 'milestone_first'}
        spec['memory']['context']['planner'] = []
        model = Model()
        episode = Episode('original', None, model, Workflow(spec), Settings(), None)
        episode.frame = png()
        episode.goals.initialize(['original'])
        episode.plan_route()
        self.assertEqual(model.seen['checkpoints'][0]['id'], 'g0')
        episode.request('critic', {'phase': 'criteria', 'original_task': 'original'}, images=[])
        self.assertEqual(model.seen, {'phase': 'criteria', 'original_task': 'original', 'strategy': {}})

    def test_both_terminal_claims_reach_independent_critic_with_preferences(self):
        class Env:
            def observe(self):
                return png()
            def execute(self, action):
                raise AssertionError('terminal claims must not consume GUI actions')
        class Model:
            settings = Settings(max_actions=2)
            def __init__(self, failure):
                self.failure, self.calls = failure, []
            def complete(self, role, state, images):
                self.calls.append((role, state))
                if role == 'converter':
                    value = {'obligations': ['task'], 'constraints': []}
                elif role == 'planner':
                    return Reply('Inspect g0.', 1, 1)
                elif role == 'solver':
                    status = 'failure' if self.failure else 'success'
                    return Reply(f'computer.terminate(status="{status}", answer="observed evidence")', 1, 1)
                elif state['phase'] == 'criteria':
                    value = {'criteria': [{'requirement': 'task', 'target': 'target', 'check': 'visible'}]}
                else:
                    value = {'accept': True, 'evidence': 'visible proof', 'checks': [
                        {'criterion': 0, 'satisfied': True, 'evidence': 'visible proof',
                         'frames': [state['current_frame_id']]}]}
                if role == 'critic' and state.get('phase') == 'review' and self.failure:
                    value['checks'][0].update(satisfied=False, blocked=True)
                return Reply(json.dumps(value), 1, 1)
        spec = default_workflow().to_dict()
        spec['strategies'] = {'solver': {'granularity': 'finish_checkpoint'},
                              'critic': {'inspection': 'milestone_first'},
                              'planner': {'horizon': 'next_checkpoint'}}
        for failure in (False, True):
            model = Model(failure)
            result = run('task', Env(), model, graph=Workflow(spec), settings=model.settings)
            self.assertEqual(result.status, 'infeasible' if failure else 'verified', result.detail)
            self.assertEqual(result.actions, 0)
            reviews = [state for role, state in model.calls if role == 'critic']
            self.assertEqual([state['phase'] for state in reviews], ['criteria', 'review'])
            self.assertEqual(reviews[0]['strategy'], {})


if __name__ == '__main__':
    unittest.main()
