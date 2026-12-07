"""Behavior tests for the trusted offline services and restricted candidate worker."""
import base64
import importlib
import io
import json
import os
from pathlib import Path
import tempfile
import time
import unittest


class RuntimeTests(unittest.TestCase):
    def api(self, name):
        try:
            return importlib.import_module('common.' + name)
        except ModuleNotFoundError:
            self.fail('runtime module missing: common.' + name)

    def test_budget_stops_before_effect_and_snapshot_is_detached(self):
        m = self.api('budget')
        budget = m.Budget({'actions': 1, 'tokens': 8})
        budget.consume('actions')
        with self.assertRaises(m.BudgetExceeded):
            budget.consume('actions')
        snapshot = budget.snapshot()
        self.assertEqual(snapshot['used']['actions'], 1)
        snapshot['used']['actions'] = 99
        self.assertEqual(budget.snapshot()['used']['actions'], 1)
        with self.assertRaises(ValueError):
            budget.consume('tokens', -1)
        with self.assertRaises(m.BudgetExceeded):
            budget.consume('unconfigured')

    def test_budget_restore_keeps_usage_monotonic(self):
        m = self.api('budget')
        budget = m.Budget({'actions': 3})
        budget.restore({'limits': {'actions': 3}, 'used': {'actions': 2}})
        budget.consume('actions')
        self.assertEqual(budget.snapshot()['used']['actions'], 3)
        for snapshot in [
            {'limits': {'actions': 3}, 'used': {'actions': 2}},
            {'limits': {'actions': 4}, 'used': {'actions': 3}},
            {'limits': {'actions': 3}, 'used': {'actions': -1}},
        ]:
            with self.assertRaises(ValueError):
                budget.restore(snapshot)

    def test_model_pending_precedes_dispatch_and_forwards_multimodal(self):
        m, b = self.api('model_client'), self.api('budget')
        ledger = []
        observed = []
        def transport(request):
            observed.append(request)
            self.assertEqual(ledger[-1]['status'], 'pending')
            return {'content': '{"action":{"type":"finish"}}',
                    'usage': {'input_tokens': 12, 'output_tokens': 6, 'cached_tokens': 2},
                    'cost_usd': 0.005}
        budget = b.Budget({'model_requests': 2, 'tokens': 10000, 'cost_usd': 1})
        client = m.ModelClient({'max_output_tokens': 40, 'max_cost_usd': 0.01},
                               transport, ledger, budget)
        result = client.complete('actor', [{'role':'user','content':'hi'}],
                                 images=['data:image/png;base64,eA=='],
                                 response_schema={'type':'object'}, phase='evaluation')
        self.assertEqual(result, {'action': {'type': 'finish'}})
        self.assertEqual(observed[0]['images'], ['data:image/png;base64,eA=='])
        self.assertEqual(observed[0]['max_output_tokens'], 40)
        self.assertEqual(ledger[-1]['status'], 'completed')
        self.assertEqual(ledger[-1]['tokens'], 18)
        self.assertEqual(ledger[-1]['cached_tokens'], 2)
        self.assertEqual(ledger[-1]['phase'], 'evaluation')

    def test_model_failure_and_malformed_response_are_accounted_once(self):
        m, b = self.api('model_client'), self.api('budget')
        for response in [None, 'not json', '[1,2]']:
            with self.subTest(response=response):
                ledger = []
                def transport(request):
                    if response is None:
                        raise OSError('transport connection lost')
                    return response
                budget = b.Budget({'model_requests': 1, 'tokens': 10000, 'cost_usd': 1})
                client = m.ModelClient(transport=transport, ledger=ledger, budget=budget)
                with self.assertRaises(m.ModelError):
                    client.complete('actor', [])
                self.assertEqual(budget.snapshot()['used']['model_requests'], 1)
                self.assertGreater(budget.snapshot()['used']['tokens'], 0)
                self.assertEqual(ledger[-1]['status'], 'failed')
                # Unknown transport effects refuse replay even in the same client.
                expected = m.ModelError if response is None else b.BudgetExceeded
                with self.assertRaises(expected):
                    client.complete('actor', [])
                self.assertEqual(len(ledger), 2)

    def test_model_records_are_available_with_a_file_ledger(self):
        m = self.api('model_client')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'calls.jsonl'
            client = m.ModelClient(ledger=path, transport=lambda request: {'content': {'ok': True}})
            client.complete('actor', [])
            self.assertTrue(hasattr(client, 'records'), 'evaluator needs in-memory accounting records')
            self.assertEqual([r['status'] for r in client.records], ['pending', 'completed'])
            resumed = m.ModelClient(ledger=path, transport=lambda request: {'content': {}})
            self.assertEqual(len(resumed.records), 2)

    def test_gui_accepts_drag_coordinates_used_in_prompts(self):
        gui = self.api('gui_broker').SimulatedGUI({'instruction': 'drag'})
        result = gui.act({'type': 'drag', 'x': 10, 'y': 20, 'to_x': 30, 'to_y': 40})
        self.assertEqual(result['history'][0]['to_x'], 30)

    def test_model_budget_reservation_blocks_transport(self):
        m, b = self.api('model_client'), self.api('budget')
        def forbidden(request):
            self.fail('transport called despite insufficient token budget')
        budget = b.Budget({'model_requests': 5, 'tokens': 1, 'cost_usd': 1})
        with self.assertRaises(b.BudgetExceeded):
            m.ModelClient(transport=forbidden, ledger=[], budget=budget).complete('actor', [])
        self.assertEqual(budget.snapshot()['used']['model_requests'], 0)

    def test_model_pending_jsonl_refuses_ambiguous_restart(self):
        m = self.api('model_client')
        with tempfile.TemporaryDirectory() as folder:
            ledger = Path(folder) / 'calls.jsonl'
            ledger.write_text(json.dumps({'request_id':'lost','status':'pending'})+'\n', encoding='utf-8')
            with self.assertRaises(m.ModelError):
                m.ModelClient(ledger=ledger, transport=lambda request: {'content': {}})

    def test_model_unknown_failure_refuses_restart(self):
        m = self.api('model_client')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'calls.jsonl'
            def disconnected(request):
                raise ConnectionError('request may already have been accepted')
            client = m.ModelClient(ledger=path, transport=disconnected)
            with self.assertRaises(m.ModelError):
                client.complete('actor', [])
            with self.assertRaises(m.ModelError):
                m.ModelClient(ledger=path, transport=disconnected)

    def test_model_completed_jsonl_can_resume_without_replay(self):
        m = self.api('model_client')
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'calls.jsonl'
            client = m.ModelClient(ledger=path, transport=lambda request: {'content': {'ok':True}})
            self.assertTrue(client.complete('actor', [])['ok'])
            resumed = m.ModelClient(ledger=path, transport=lambda request: {'content': {'ok':True}})
            self.assertTrue(resumed.complete('actor', [])['ok'])
            records = [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
            self.assertEqual(len(records), 4)
            self.assertNotEqual(records[0]['request_id'], records[2]['request_id'])

    def test_gui_png_changes_and_goals_stay_private(self):
        m = self.api('gui_broker')
        gui = m.SimulatedGUI({'instruction':'Type hello, then finish.', 'goal':{'text':'hello'}})
        first = gui.observe()
        self.assertTrue(first['synthetic'])
        self.assertNotIn('goal', first)
        self.assertNotIn('score', first)
        png = base64.b64decode(first['screenshot'].split(',', 1)[1])
        self.assertEqual(png[:8], b'\x89PNG\r\n\x1a\n')
        next_obs = gui.act({'type':'type', 'text':'hello'})
        self.assertNotEqual(first['screenshot'], next_obs['screenshot'])
        self.assertEqual(gui.score(), 0.0)
        gui.finish()
        self.assertEqual(gui.score(), 1.0)
        with self.assertRaises(RuntimeError):
            gui.observe()

    def test_gui_common_actions_and_click_goal(self):
        m = self.api('gui_broker')
        gui = m.SimulatedGUI({'instruction':'Click target.', 'goal':{'clicked':[120,140]}})
        actions = [
            {'type':'click','x':120,'y':140},
            {'type':'double_click','x':3,'y':4},
            {'type':'drag','start':[1,2],'end':[20,30]},
            {'type':'scroll','dx':0,'dy':2},
            {'type':'type','text':'abc'},
            {'type':'hotkey','keys':['CTRL','A']},
            {'type':'wait','seconds':0},
        ]
        previous = gui.observe()['screenshot']
        for action in actions:
            result = gui.act(action)
            self.assertNotEqual(previous, result['screenshot'])
            previous = result['screenshot']
        self.assertEqual(len(result['history']), len(actions))
        gui.act({'type':'finish'})
        self.assertEqual(gui.score(), 1.0)
        with self.assertRaises(RuntimeError):
            gui.act({'type':'click','x':1,'y':2})

    def test_gui_invalid_actions_have_no_effect(self):
        m = self.api('gui_broker')
        gui = m.SimulatedGUI({'instruction':'test'})
        before = gui.observe()
        for action in [{'type':'shell','command':'whoami'}, {'type':'click','x':9999,'y':1}, {'type':'type'}]:
            with self.assertRaises(ValueError):
                gui.act(action)
        after = gui.observe()
        self.assertEqual(before['history'], after['history'])
        self.assertEqual(before['screenshot'], after['screenshot'])

    def test_worker_allows_control_flow_and_rpc(self):
        m = self.api('isolation')
        calls = []
        def handler(method, params):
            calls.append((method, params))
            if method == 'observe':
                return {'history':[], 'screenshot':'synthetic'}
            if method == 'llm':
                return {'action': {'type':'type','text':'hello'}}
            return {'finished': method == 'finish'}
        code = '''def run(task, ctx):
    observations = []
    for n in range(2):
        observations.append(ctx.observe())
    response = ctx.llm("actor", [{"role":"user","content":task["instruction"]}], images=[observations[-1]["screenshot"]])
    ctx.act(response["action"])
    ctx.finish("done")
'''
        result = m.run_candidate(code, {'instruction':'hello'}, handler)
        self.assertEqual(result['status'], 'finished', result)
        self.assertEqual(result['answer'], 'done')
        self.assertEqual([x[0] for x in calls], ['observe','observe','llm','act','finish'])
        self.assertEqual(calls[2][1]['images'], ['synthetic'])

    def test_worker_denies_host_capabilities_and_scoring(self):
        m = self.api('isolation')
        bodies = ['import os\n    return os.getcwd()', 'return open("secret")',
                  'return ctx.score()', 'return ctx.__dict__',
                  'return getattr(ctx, "_rpc")',
                  'return "{0.__class__}".format(ctx)',
                  'return (lambda: 1).__globals__']
        for body in bodies:
            with self.subTest(body=body):
                code = 'def run(task, ctx):\n    '+body+'\n'
                with self.assertRaises(ValueError):
                    m.validate_candidate(code)
                result = m.run_candidate(code, {}, lambda method, params: {})
                self.assertEqual(result['status'], 'program_error')

    def test_worker_requires_run_entrypoint(self):
        m = self.api('isolation')
        for code in ['x = 1', 'def run():\n    pass', 'async def run(task, ctx):\n    pass']:
            with self.assertRaises(ValueError):
                m.validate_candidate(code)

    def test_worker_timeout_kills_infinite_loop(self):
        m = self.api('isolation')
        start = time.monotonic()
        result = m.run_candidate('def run(task, ctx):\n    while True:\n        pass', {}, lambda method, params: {}, timeout=0.3)
        self.assertEqual(result['status'], 'timeout')
        self.assertLess(time.monotonic() - start, 3)

    def test_worker_classifies_budget_and_program_errors(self):
        m, b = self.api('isolation'), self.api('budget')
        def stop(method, params):
            raise b.BudgetExceeded('actions exhausted')
        self.assertEqual(m.run_candidate('def run(task, ctx):\n    ctx.observe()', {}, stop)['status'], 'budget_stop')
        result = m.run_candidate('def run(task, ctx):\n    return 1 / 0', {}, lambda method, params: {})
        self.assertEqual(result['status'], 'program_error')

    def test_worker_finish_prevents_subsequent_parent_calls(self):
        m = self.api('isolation')
        calls = []
        def handler(method, params):
            calls.append(method)
            return {}
        result = m.run_candidate('def run(task, ctx):\n    ctx.finish("ok")\n    ctx.observe()', {}, handler)
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(result['answer'], 'ok')
        self.assertEqual(calls, ['finish'])

    def test_worker_normalizes_finish_action_to_finish_rpc(self):
        m = self.api('isolation')
        calls = []
        def handler(method, params):
            calls.append((method, params))
            return {}
        result = m.run_candidate('def run(task, ctx):\n    ctx.act({"type":"finish","answer":"done"})', {}, handler)
        self.assertEqual(result['status'], 'finished')
        self.assertEqual(calls, [('finish', {'answer':'done'})])

    def test_worker_without_finish_is_program_error(self):
        m = self.api('isolation')
        result = m.run_candidate('def run(task, ctx):\n    return "unreported"', {}, lambda method, params: {})
        self.assertEqual(result['status'], 'program_error')


if __name__ == '__main__':
    unittest.main()
