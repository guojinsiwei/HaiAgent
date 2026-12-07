"""Read-only code review plus disposable offline reproductions; no fixes/APIs."""
from pathlib import Path
import json
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'sources/bestfgs-project/src'),
               str(ROOT/'sources/bestfgs-project/tests')]
from bestfgs.delivery_safety import BootDeliveryGuard
from bestfgs.lean_runtime import LeanTaskRunner
from bestfgs.lean_memory import action_key
from bestfgs.lean_protocol import LeanConfig
from bestfgs.models import TaskSpec
from bestfgs.lean_audit import read_trace
from test_lean import FakeEnvironment, Scripted, LeanTests, run_action, SUBMIT


def memory_metadata():
    original = run_action('cat', 'config.txt',
        expected_observation=dict(kind='output',contains='version=1'))
    revised = dict(original,expected_observation=dict(kind='output',contains='version=2'))
    same = action_key(original) == action_key(revised)
    changed = LeanTaskRunner._action_core(original) != LeanTaskRunner._action_core(revised)
    return dict(issue='expectation_metadata_counted_as_action_change',
                reproduced=same and changed, executable_unchanged=same,
                memory_action_changed_would_be=changed)


def boot_blindspots():
    rows = []
    variants = {
        'comment_keeps_old_shell_literal': '// exec("sh", argv);\nvoid boot(){exec("pgtbltest", argv);}',
        'removed_dispatch_not_detected': 'void boot(){return;}',
        'variable_dispatch_not_detected': 'void boot(){char *cmd="pgtbltest";exec(cmd, argv);}',
    }
    for name, content in variants.items():
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); (root/'pgtbl/user').mkdir(parents=True)
            (root/'pgtbl/kernel').mkdir()
            (root/'pgtbl/Makefile').write_text('fixture')
            (root/'pgtbl/kernel/proc.c').write_text('fixture')
            (root/'pgtbl/user/pgtbltest.c').write_text('fixture')
            init = root/'pgtbl/user/init.c'
            init.write_text('void boot(){exec("sh", argv);}')
            guard = BootDeliveryGuard(root)
            init.write_text(content)
            report = guard.check()
            rows.append(dict(issue=name,reproduced=report['passed'],
                             guard_passed=report['passed'], automatic_revert=report['automatic_revert']))
    return rows


def old_fixture_format_failure():
    # Equivalent prefix to the legacy intervention test. Its memory-admission
    # action lacks the structured review required by the current protocol.
    memory = dict(kind='blocker',conclusion='Parsing config failed',condition='config unchanged',
                  operation='parse-config',targets=['config.txt'],evidence_ids=['E1'])
    actions = [run_action('read','config.txt'),
               dict(action='checkpoint',label='evidence',hypothesis='retain',memory=memory),
               run_action('python','parse-config','config.txt'),
               run_action('artifact','result.json','v1'),SUBMIT]
    with tempfile.TemporaryDirectory() as tmp:
        env = FakeEnvironment(); env.dependencies['config.txt']='file:v1'
        runner = LeanTaskRunner(env,Scripted(actions),Scripted([]),
            LeanConfig(max_turns=30,max_tools=20),Path(tmp)/'trace')
        result = runner.run(TaskSpec('fixture','Complete the public task'))
        events = read_trace(Path(tmp)/'trace/events.jsonl')
        errors = [e.get('protocol_error') for e in events if e['event']=='protocol_error']
        return dict(issue='legacy_memory_fixture_missing_current_review',
                    stop_reason=result['stop_reason'],memory_interventions=result['mechanism_utilization']['memory_interventions'],
                    protocol_errors=errors,model_calls='scripted_only')


def main():
    # Rerun migrated fixtures with the actual review protocol enabled.
    names = ['test_action_conditioned_memory_reminds_before_execution_and_audits_followup',
             'test_deliberate_same_action_runs_after_one_memory_reminder',
             'test_memory_is_in_fixed_panel_after_old_history_eviction',
             'test_memory_preserved_but_marked_historical_after_restore',
             'test_memory_reconsideration_to_submit_does_not_leak_into_later_tool']
    result = unittest.TestResult()
    unittest.TestSuite(LeanTests(name) for name in names).run(result)
    report = dict(release='DHv1',paid_api_calls=0,
                  scope='audit_only_no_algorithm_or_policy_changes',
                  reproduced_defects=[memory_metadata(),*boot_blindspots()],
                  intentionally_invalid_legacy_reply=old_fixture_format_failure(),
                  migrated_fixtures_with_review_protocol_enabled=dict(
                      tests_run=result.testsRun, failures=[case.id() for case,_ in result.failures],
                      errors=[case.id() for case,_ in result.errors],
                      passed=result.wasSuccessful(), production_config_changed=False))
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return int(not result.wasSuccessful() or any(row['reproduced'] for row in report['reproduced_defects']))


if __name__ == '__main__':
    raise SystemExit(main())
