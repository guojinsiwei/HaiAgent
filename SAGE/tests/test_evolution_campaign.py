"""Campaign isolation and financial admission checks, without model/GUI calls."""
import importlib.util
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ENTRY = Path(__file__).parents[1] / 'experiments/evolution_campaign.py'
if not ENTRY.exists():
    ENTRY = Path(__file__).parents[1] / 'evolution_campaign.py'
SPEC = importlib.util.spec_from_file_location('campaign_under_test', ENTRY)
C = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(C)


class CampaignTests(unittest.TestCase):
    def test_actor_constructs_and_applies_role_caps_without_changing_settings(self):
        from sage3 import Settings
        from dataclasses import asdict
        response = SimpleNamespace(usage=SimpleNamespace(prompt_tokens=5, completion_tokens=2),
            choices=[SimpleNamespace(message=SimpleNamespace(content='OK'), finish_reason='stop')], id='test', model='fixture')
        payloads = []
        def complete(sdk, role, category, **kwargs):
            payloads.append((role, category, kwargs))
            return response
        fake_sdk = SimpleNamespace(close=lambda: None)
        with TemporaryDirectory() as tmp, patch.object(C, 'ROOT', Path(tmp)), patch.dict('sys.modules', {'openai': SimpleNamespace(OpenAI=lambda **_: fake_sdk)}), patch.object(C, 'metered', complete):
            key = Path(tmp) / 'key'
            key.write_text('fixture')
            C.write(Path(tmp) / 'runtime.json', {'base_url': 'https://fixture.invalid', 'api_key_file': str(key)})
            C.write(Path(tmp) / 'plan.json', {'settings': asdict(Settings()), 'role_output_caps': {'solver': 32768}})
            actor = C.client_for(Path(tmp), 'train')
            actor.complete('solver', {}, [])
            actor.complete('monitor', {}, [])
            self.assertEqual([x[2]['max_tokens'] for x in payloads], [32768, 8192])
            self.assertEqual(actor.settings.max_tokens, 8192)
            self.assertEqual(payloads[0][1], 'train.project')

    def test_three_seed_limit_and_independent_failures(self):
        import threading
        import time
        active = 0
        peak = 0
        seen = []
        mutex = threading.Lock()
        def seed_work(plan, seed):
            nonlocal active, peak
            with mutex:
                active += 1
                peak = max(peak, active)
                seen.append(seed)
            time.sleep(.05)
            with mutex:
                active -= 1
            if seed == 2:
                raise RuntimeError('isolated seed failure')
        fake_lock = SimpleNamespace(flock=lambda *_: None, LOCK_EX=1, LOCK_NB=2)
        with TemporaryDirectory() as tmp, patch.object(C, 'ROOT', Path(tmp)), patch.dict('sys.modules', {'fcntl': fake_lock, 'wz7_env': SimpleNamespace(verify_pins=lambda: None)}), patch.object(C, 'validate'), patch.object(C, 'run_seed', seed_work):
            C.write(Path(tmp) / 'plan.json', {'seeds': [1, 2, 3, 4, 5]})
            with self.assertRaisesRegex(RuntimeError, 'Seed failures'):
                C.run()
            self.assertEqual(sorted(seen), [1, 2, 3, 4, 5])
            self.assertEqual(peak, 3)
            self.assertEqual(C.read(Path(tmp) / 'seed-2-status.json')['state'], 'blocked')

    def test_graph_search_retains_all_five_roles(self):
        from sage3.core import ROLES
        pool = C.graphs()
        self.assertEqual(len(pool), 17)
        self.assertEqual(len({g.identity for g in pool}), 17)
        for g in pool:
            self.assertEqual({r for v in g.to_dict().values() for r in v}, set(ROLES))

    def test_disjoint_ids_do_not_allow_shared_asset_group(self):
        from sage3 import Graph, Settings
        from dataclasses import asdict
        plan = dict(settings=asdict(Settings()), initial_graph=Graph().to_dict(),
            splits={'train': ['a'], 'validation': ['b'], 'test': ['c']},
            tasks=[{'uuid': x, 'group': 'shared' if x != 'c' else 'c'} for x in 'abc'], rounds=1, seeds=[1])
        with self.assertRaisesRegex(ValueError, 'group crosses'):
            C.validate(plan)

    def billing(self, create, cap=2000000):
        fake_fcntl = SimpleNamespace(LOCK_EX=1, flock=lambda *_: None)
        with TemporaryDirectory() as tmp, patch.object(C, 'ROOT', Path(tmp)), patch.dict('sys.modules', {'fcntl': fake_fcntl}):
            C.write(Path(tmp) / 'plan.json', dict(request_reservation_tokens=1131072, max_total_tokens=cap, max_total_calls=2, request_interval_seconds=0))
            sdk = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
            try:
                result = C.metered(sdk, 'solver', 'test.project', max_tokens=32768)
                error = None
            except Exception as exc:
                result, error = None, exc
            return result, error, C.read(Path(tmp) / 'budget-state.json') if (Path(tmp) / 'budget-state.json').exists() else None, [json.loads(x) for x in (Path(tmp) / 'billing.jsonl').read_text().splitlines()] if (Path(tmp) / 'billing.jsonl').exists() else []

    def test_known_usage_settles_once(self):
        response = SimpleNamespace(usage=SimpleNamespace(total_tokens=123, model_dump=lambda: {'total_tokens': 123}))
        result, error, state, rows = self.billing(lambda **_: response)
        self.assertIsNone(error)
        self.assertEqual(state['reserved'], 0)
        self.assertEqual(state['spent'], 123)
        self.assertEqual([r['status'] for r in rows], ['reserved', 'settled'])
        self.assertEqual(rows[0]['max_tokens'], 32768)

    def test_ambiguous_request_retains_reservation_without_retry(self):
        calls = []
        def failure(**_):
            calls.append(1)
            raise TimeoutError('unknown provider outcome')
        _, error, state, rows = self.billing(failure)
        self.assertIsInstance(error, TimeoutError)
        self.assertEqual(len(calls), 1)
        self.assertEqual(state['reserved'], 1131072)
        self.assertEqual(rows[-1]['status'], 'unknown')

    def test_budget_rejects_before_provider(self):
        calls = []
        _, error, _, rows = self.billing(lambda **_: calls.append(1), cap=1)
        self.assertIsInstance(error, RuntimeError)
        self.assertFalse(calls)
        self.assertFalse(rows)


if __name__ == '__main__':
    unittest.main()
