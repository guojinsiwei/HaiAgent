import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from sage_addon import Addon
from sage_addon.__main__ import install


class AddonTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.config = dict(database=str(Path(self.tmp.name) / 'memory.sqlite'), scope='bench', split='train')
        self.addon = Addon(self.config)

    def tearDown(self):
        self.addon.close()
        self.tmp.cleanup()

    def start(self):
        return self.addon.handle(dict(session_id='s', hook_event_name='UserPromptSubmit', prompt='Save document as docx'))

    def test_train_memory_retrieval_and_scope_isolation(self):
        self.addon.store.learn(scope='bench', task='Save document', lesson='Select docx in Save As.', score=1, split='train')
        result = self.start()
        self.assertIn('Select docx', result['hookSpecificOutput']['additionalContext'])
        self.assertEqual(self.addon.store.retrieve('other-benchmark', 'Save document'), [])
        with self.assertRaises(ValueError):
            self.addon.store.learn(scope='bench', task='Save', lesson='leaked', score=1, split='test')

    def test_repeated_tool_triggers_recovery_with_all_roles_observable(self):
        self.start()
        event = dict(session_id='s', hook_event_name='PostToolUse', tool_name='click', tool_input={'x': 1}, tool_response={'success': True})
        self.assertEqual(self.addon.handle(event), {})
        self.assertIn('planner', self._path_after(event))
        self.addon.handle(dict(session_id='s', hook_event_name='Stop'))
        rows = self.addon.store.db.execute("SELECT data FROM events WHERE event='role'").fetchall()
        self.assertEqual({json.loads(r[0])['role'] for r in rows}, {'converter', 'planner', 'monitor', 'critic'})
        self.assertTrue(self.addon.store.db.execute("SELECT 1 FROM events WHERE event='host_solver'").fetchone())

    def _path_after(self, event):
        self.addon.handle(event)
        return json.loads(self.addon.store.db.execute("SELECT data FROM events WHERE event='path' ORDER BY seq DESC LIMIT 1").fetchone()[0])['path']

    def test_unknown_call_is_not_retried(self):
        calls = []
        def failure(role, state):
            calls.append(role)
            raise TimeoutError()
        self.addon.model = failure
        with self.assertRaises(TimeoutError):
            self.start()
        with self.assertRaises(RuntimeError):
            self.start()
        self.assertEqual(calls, ['converter'])

    def test_followup_preserves_task_and_stop_does_not_claim_success(self):
        self.start()
        self.addon.handle(dict(session_id='s', hook_event_name='UserPromptSubmit', prompt='Try another route'))
        self.assertEqual(self.addon.store.db.execute('SELECT task FROM sessions').fetchone()[0], 'Save document as docx')
        self.assertEqual(self.addon.handle(dict(session_id='s', hook_event_name='Stop')), {})
        self.assertEqual(self.addon.store.db.execute('SELECT count(*) FROM experience').fetchone()[0], 0)

    def test_install_preserves_host_hooks_and_is_idempotent(self):
        p = Path(self.tmp.name) / '.codex/hooks.json'
        p.parent.mkdir()
        p.write_text(json.dumps({'hooks': {'Stop': [{'hooks': [{'command': 'existing-hook'}]}]}}))
        install(self.tmp.name, 'config.json')
        first = p.read_text()
        install(self.tmp.name, 'config.json')
        self.assertEqual(first, p.read_text())
        self.assertIn('existing-hook', first)

    def test_real_hook_process_reopens_persisted_memory(self):
        import os
        import subprocess
        import sys
        self.addon.store.learn(scope='bench', task='Save document', lesson='Choose docx format.', score=1, split='train')
        config = Path(self.tmp.name) / 'config.json'
        config.write_text(json.dumps(self.config))
        environment = dict(os.environ, PYTHONPATH=str(Path(__file__).resolve().parents[1] / 'src'))
        for event in [dict(hook_event_name='UserPromptSubmit', prompt='Save document as docx'),
                      dict(hook_event_name='PostToolUse', tool_name='click', tool_response={'isError': True})]:
            result = subprocess.run([sys.executable, '-m', 'sage_addon', '--config', str(config), 'hook'],
                input=json.dumps(dict(session_id='external-session', **event)), capture_output=True,
                text=True, env=environment, check=True, timeout=20)
            output = json.loads(result.stdout)
            self.assertIn('docx', output['hookSpecificOutput']['additionalContext'])
            self.assertEqual(result.stderr, '')

    def test_adviser_usage_is_separate_and_call_limit_is_enforced(self):
        self.addon.config['max_adviser_calls'] = 1
        self.addon.model = lambda role, state: ('Guidance', {'input_tokens': 10, 'output_tokens': 5})
        with self.assertRaises(RuntimeError):
            self.start()  # Converter settles; Planner is rejected before submission.
        row = self.addon.store.db.execute('SELECT status,usage FROM calls').fetchone()
        self.assertEqual(row[0], 'settled')
        self.assertEqual(json.loads(row[1]), {'input_tokens': 10, 'output_tokens': 5})


if __name__ == '__main__':
    unittest.main()
