import unittest
from unittest.mock import patch
import paired_health_guard as guard


def failure(kind='transport', count=1):
    return {'status': 'search_error', 'stop_reason': 'model_unavailable', 'model_usage': {'last_failure_kind': kind}, 'attempt_count': count}


class GuardTests(unittest.TestCase):
    def test_dns_can_retry_within_limit(self):
        state = failure(count=2)
        log = '[API] 本次模型请求未成功：URLError: Temporary failure in name resolution'
        self.assertEqual(guard.decide({'raw/a': state, 'bestfgs/a': None}, {'raw/a': log}, 1), ('recover', ['raw/a']))

    def test_normal_completed_failure_is_never_retried(self):
        state = failure('model_output')
        state['status'] = 'completed'
        self.assertEqual(guard.decide({'raw/a': state}, {}, 0), ('completed', []))

    def test_model_output_error_is_not_transport_retry(self):
        self.assertFalse(guard.retry_reason(failure('model_output'), '[API] 本次模型请求未成功：Extra data')[0])

    def test_third_attempt_and_global_cap_stop(self):
        self.assertEqual(guard.retry_reason(failure(count=3), '')[1], 'task_retry_limit')
        self.assertEqual(guard.decide({'a': None}, {}, 20)[0], 'needs_attention')

    def test_last_error_not_historical_dns_controls_retry(self):
        log = '[API] 本次模型请求未成功：URLError\n[API] HTTP请求失败：状态码=401'
        self.assertEqual(guard.retry_reason(failure(), log)[1], 'credential_balance_or_request_error')

    def test_auth_balance_errors_never_retry(self):
        for code in (400, 401, 402, 403, 404):
            self.assertFalse(guard.retry_reason(failure(), f'[API] HTTP请求失败：状态码={code}')[0])

    def test_unknown_and_validation_errors_need_attention(self):
        state = failure()
        state['error'] = 'seed changed'
        self.assertFalse(guard.retry_reason(state, '[API] 本次模型请求未成功：URLError')[0])
        self.assertEqual(guard.decide({'a': {'status': 'running'}}, {}, 0)[0], 'needs_attention')

    def test_remaining_pending_work_can_continue(self):
        self.assertEqual(guard.decide({'a': {'status': 'completed'}, 'b': None}, {}, 0), ('continue_pending', []))

    def test_exact_worker_process_matching(self):
        args = [guard.PYTHON, str(guard.PROJECT / 'run_comparison.py'), 'run', '--output-root', str(guard.OUTPUT), '--shard-index', '0']
        self.assertTrue(guard.process_matches(args, 0))
        self.assertFalse(guard.process_matches(args, 1))
        self.assertFalse(guard.process_matches(['bash', '-c', ' '.join(args)], 0))
        args[2] = 'plan'
        self.assertFalse(guard.process_matches(args, 0))

    def test_already_running_only_reports_does_not_launch(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp:
            obj = guard.Guard.__new__(guard.Guard)
            obj.index, obj.ids, obj.child = 0, ['a'], None
            obj.restarts, obj.permanent_block = 0, None
            with (patch.object(guard, 'OUTPUT', Path(tmp)),
                  patch.object(guard, 'read_json', return_value=None),
                  patch.object(guard, 'processes', return_value=([123], [])),
                  patch.object(obj, 'status') as status,
                  patch.object(guard, 'api_probe') as api,
                  patch.object(guard.subprocess, 'Popen') as launch):
                obj.tick()
                self.assertEqual(status.call_args.args[0], 'running')
                api.assert_not_called()
                launch.assert_not_called()


if __name__ == '__main__':
    unittest.main()
