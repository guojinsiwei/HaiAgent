import io
import json
import queue
import unittest
from types import SimpleNamespace
from python.runtime import ControllerBridge, RunStop
from python.suz_agent import SUZAgent


class CheckpointFailureTests(unittest.TestCase):
    def test_stopping_with_unavailable_controller_still_returns_fail_without_model_retry(self):
        def unavailable(*args, **kwargs):
            raise RunStop('controller exited')
        agent = object.__new__(SUZAgent)
        agent.stopped = None
        agent.predictions = 0
        agent.max_steps = 0
        agent.bridge = SimpleNamespace(call=unavailable)
        events = []
        agent._audit = lambda event, data: events.append(event)
        result = agent.predict('inspect desktop', {})
        self.assertEqual(result[1], ['FAIL'])
        self.assertEqual(result[2]['suz_status'], 'prediction limit reached')
        self.assertEqual(events, ['controller_halt_unavailable', 'stopped'])

    def test_persistence_failure_stops_instead_of_requesting_model_protocol_repair(self):
        bridge = object.__new__(ControllerBridge)
        bridge.process = SimpleNamespace(stdin=io.StringIO(),poll=lambda:None)
        bridge.messages = queue.Queue()
        bridge.messages.put(json.dumps({'ok': False, 'fatal': True, 'error': 'checkpoint locked'}))
        with self.assertRaisesRegex(RunStop, 'controller checkpoint unavailable'):
            bridge.call('apply', role='planner', value={})

    def test_invalid_role_output_remains_a_repairable_protocol_error(self):
        bridge = object.__new__(ControllerBridge)
        bridge.process = SimpleNamespace(stdin=io.StringIO(),poll=lambda:None)
        bridge.messages = queue.Queue()
        bridge.messages.put(json.dumps({'ok': False, 'fatal': False, 'error': 'unknown evidence'}))
        with self.assertRaisesRegex(ValueError, 'unknown evidence'):
            bridge.call('apply', role='converter', value={})
