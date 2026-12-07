"""Second-pass defect reproductions only; no production changes or real API."""
from collections import Counter
from dataclasses import replace
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT/'sources/bestfgs-project/src'),
               str(ROOT/'sources/bestfgs-project/tests')]
from bestfgs.lean_audit import read_trace
from bestfgs.lean_environment import LiveWorkspace
from bestfgs.lean_memory import action_key
from bestfgs.lean_protocol import LeanConfig
from bestfgs.lean_runtime import LeanTaskRunner
from bestfgs.contrastive_exploration import ContrastiveExploration
from bestfgs.expectation import prepare, observe, evaluate
from bestfgs.models import TaskSpec, CommandSpec, CommandResult
from bestfgs.retrac_adapter import RetracModelConfig, OpenAICompatibleJSONClient
from bestfgs.tool_outcomes import assess
from test_lean import FakeEnvironment, Scripted, run_action, SUBMIT, memory_response


def config(**extra):
    return replace(LeanConfig(max_turns=10,max_tools=10,memory_reliability=True,
        outcome_reliability=True,contrastive_mode='orthogonal',contrastive_predictions=False),**extra)


def exercise(actions, environment=None):
    with tempfile.TemporaryDirectory() as tmp:
        actor = Scripted(actions)
        runner = LeanTaskRunner(environment or FakeEnvironment(),actor,Scripted([]),
            config(max_turns=len(actions)),Path(tmp)/'audit')
        result = runner.run(TaskSpec('second-pass-fixture','Inspect config test and create output'))
        events = read_trace(Path(tmp)/'audit/events.jsonl')
        return result,events,runner,actor


def blocked_history():
    original = run_action('read','config.txt')
    result,events,runner,_ = exercise([original,dict(original),SUBMIT])
    turns = runner.conversation.turns
    second = turns[1]['feedback']
    return dict(issue='blocked_action_archives_previous_tool_observation',
        reproduced=result['mechanism_utilization']['action_loop_blocks']==1 and 'evidence' in second
                   and not second.get('not_executed'),
        actual_tool_calls=result['tool_calls'],blocked_turn_feedback=second,
        correct_last_feedback_in_panel=next(e for e in events if e['event']=='action_loop_block')['reason'])


def blocked_memory_chain():
    environment = FakeEnvironment(); environment.dependencies['config.txt']='file:v1'
    first = run_action('read','config.txt')
    memory = dict(kind='finding',conclusion='Config test output was observed',
        condition='config unchanged',targets=['config.txt'],evidence_ids=['E1'])
    blocked = memory_response(dict(first,uses_memory=['M1'],memory_reason='Reuse the config observation.'))
    unrelated = memory_response(run_action('write','unrelated-new-workspace'))
    actions = [first,dict(action='checkpoint',label='retain',hypothesis='observed config',memory=memory),
               blocked,unrelated,memory_response(SUBMIT)]
    result,events,runner,_ = exercise(actions,environment)
    followup = [e for e in events if e['event']=='memory_followup_outcome']
    return dict(issue='blocked_memory_followup_attaches_to_later_different_execution',
        reproduced=any(e.get('revised_action',{}).get('argv')==first['argv']
            and e.get('command_key')==action_key(unrelated) for e in followup),
        action_loop_blocks=result['mechanism_utilization'].get('action_loop_blocks',0),
        mechanism_utilization=result['mechanism_utilization'],
        followups=followup,actual_executed=runner.environment.executed)


def purpose_only_change():
    action = run_action('cat','config.txt')
    revised = dict(action,purpose='Try a novel strategy without changing the executable')
    return dict(issue='purpose_only_rewrite_still_credited_as_action_change',
        reproduced=action_key(action)==action_key(revised)
            and LeanTaskRunner._action_core(action)!=LeanTaskRunner._action_core(revised),
        command_keys_equal=action_key(action)==action_key(revised))


def fallback_root():
    class Gate(ContrastiveExploration):
        def _emit(self,*args,**kwargs): pass
        _action_core = staticmethod(LeanTaskRunner._action_core)
    gate = Gate(); gate.config = config(); gate.environment = FakeEnvironment()
    gate.counts = Counter(); gate._init_contrastive()
    gate.contrastive_episode = dict(id='X1',phase='plan')
    gate.contrastive_visible_anchors = [dict(dependencies={'config.txt':'file:v1'})]
    action = run_action('cat','config.txt')
    gate._contrastive_before(action)
    fallback = gate._contrastive_before(action)['fallback_action']
    if os.name != 'posix':
        return dict(issue='diagnostic_fallback_hardcodes_app_on_nonchroot_backend',
            status='requires_linux_reproduction',hardcoded_app='Path("/app")' in fallback['argv'][2])
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); seed = root/'seed'; seed.mkdir()
        (seed/'config.txt').write_text('DHV1_ISOLATED_CONFIG_SENTINEL')
        env = LiveWorkspace(seed,root/'run')
        result = env.execute(fallback,time.monotonic()+5)
        return dict(issue='diagnostic_fallback_hardcodes_app_on_nonchroot_backend',
            reproduced='DHV1_ISOLATED_CONFIG_SENTINEL' not in result.stdout,
            return_code=result.return_code,stdout=result.stdout,stderr=result.stderr,
            backend='LiveWorkspace with relative cwd, not /app chroot',correct_file_exists=True)


def ancestor_symlink():
    if os.name != 'posix':
        return dict(issue='dependency_observer_follows_ancestor_symlink_outside_workspace',
                    status='requires_linux_reproduction')
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp); seed = root/'seed'; seed.mkdir()
        outside = root/'outside'; outside.mkdir()
        (outside/'fixture.txt').write_text('public out-of-workspace test fixture')
        env = LiveWorkspace(seed,root/'run')
        (env.workspace/'link').symlink_to(outside,target_is_directory=True)
        path = 'link/fixture.txt'
        observed = env.dependency_state([path])
        contract = prepare(dict(kind='file_state',path=path,state='file'))
        after = observe(env,contract)
        command = run_action('true')
        result = CommandResult(CommandSpec(('true',),'fixture'),0,'','',0)
        review = evaluate(contract,command,result,assess(result),after,after)
        return dict(issue='dependency_observer_follows_ancestor_symlink_outside_workspace',
            reproduced=observed[path].startswith('file:') and review['status']=='matched',
            observed_state=observed[path],expectation_status=review['status'],
            actual_path_is_outside_workspace=True,only_synthetic_public_fixture_read=True)


def deadline_retry():
    clock = [0.0]; request_starts = []
    model = RetracModelConfig('fixture','https://invalid.example','synthetic-not-a-key',
        request_attempts=2,parse_attempts=1,timeout_seconds=3,max_wall_time_seconds=3,
        retry_interval_seconds=2,max_retry_interval_seconds=2)
    client = OpenAICompatibleJSONClient(model)
    def request(**kwargs):
        request_starts.append(clock[0]); clock[0] += 2.5
        content = '{invalid' if len(request_starts)==1 else json.dumps(SUBMIT)
        return json.dumps(dict(choices=[dict(message=dict(content=content),finish_reason='stop')])).encode()
    def sleep(seconds): clock[0] += seconds
    with tempfile.TemporaryDirectory() as tmp, \
         patch('bestfgs.lean_runtime.time.monotonic',side_effect=lambda:clock[0]), \
         patch('bestfgs.retrac_adapter.time.sleep',side_effect=sleep), \
         patch.object(OpenAICompatibleJSONClient,'_request_bytes',side_effect=request):
        runner = LeanTaskRunner(FakeEnvironment(),client,Scripted([]),
            config(max_turns=1,wall_seconds=3),Path(tmp)/'audit')
        result = runner.run(TaskSpec('deadline-fixture','Do not exceed the wall deadline'))
        return dict(issue='transport_retry_starts_after_task_deadline',
            reproduced=any(t>=runner.deadline for t in request_starts),
            simulated_wire_request_start_seconds=request_starts,deadline_seconds=runner.deadline,
            measured_simulated_wall_seconds=result['wall_seconds'],stop_reason=result['stop_reason'],
            logical_requests=result['interaction_rounds'],simulated_wire_attempts=client.api_request_count,
            actual_network_requests=0)


def main():
    report = dict(release='DHv1',scope='diagnostic probe does not modify production source/config',
        paid_api_calls=0,findings=[blocked_history(),blocked_memory_chain(),purpose_only_change(),
                                 fallback_root(),ancestor_symlink(),deadline_retry()])
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
