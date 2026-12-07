"""Offline boundary checks; no credentials, server connections or inference."""
import ast
import datetime as dt
from pathlib import Path
import unittest

source = ast.parse(Path(__file__).with_name('api_watch.py').read_text())
functions = [node for node in source.body if isinstance(node, ast.FunctionDef) and node.name in ('eligible', 'safe_capacity')]
deadline = dt.datetime(2026, 10, 27, 22, 30, tzinfo=dt.timezone.utc).timestamp()
scope = {'DEADLINE': deadline}
exec(compile(ast.Module(body=functions, type_ignores=[]), '<watch-boundaries>', 'exec'), scope)


class Boundaries(unittest.TestCase):
    def test_only_provider_credit_auth_hold(self):
        for status in (401, 402, 403):
            self.assertTrue(scope['eligible']({'http_status': status}, deadline-1))
        for status in (200, 400, 429, 500, None):
            self.assertFalse(scope['eligible']({'http_status': status}, deadline-1))
        self.assertTrue(scope['eligible']({'http_status':429,'provider_error_type':'insufficient_quota'},deadline-1))
        self.assertFalse(scope['eligible']({'http_status':429,'provider_error_type':'rate_limit'},deadline-1))

    def test_explicit_cutoff(self):
        self.assertFalse(scope['eligible']({'http_status': 402}, deadline))
        self.assertFalse(scope['eligible']({'http_status': 402}, deadline+1))

    def test_capacity_requires_memory_and_disk(self):
        self.assertEqual(scope['safe_capacity'](24, 79, 100), 24)
        self.assertEqual(scope['safe_capacity'](24, 100, 79), 24)
        self.assertEqual(scope['safe_capacity'](24, 80, 80), 32)
        self.assertEqual(scope['safe_capacity'](40, 100, 100), 40)


if __name__ == '__main__':
    unittest.main()
