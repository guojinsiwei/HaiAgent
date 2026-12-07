"""Execute a pinned, bounded collaboration graph through the native role path.

The controller owns graph interpretation and evidence retrieval. This host only
executes admitted role operations, preserving the existing meter and validators.
It never executes GUI actions, generated code, or independent completion checks.
"""
from __future__ import annotations

import copy
import re

from .runtime import RunStop

MAX_ROLE_OPERATIONS = 3
ROLES = frozenset({'converter', 'monitor', 'planner'})


def _require(condition, message):
    if not condition:
        raise ValueError('workflow host protocol: ' + message)


def execute_workflow(agent, hook='before_solver'):
    """Run at most one controller-admitted workflow for the observed frame.

    A controller-reported abort returns to the original gated task flow. A lost
    RPC or model transport raises RunStop without replaying a pending operation.
    Legacy configurations do not issue any extra RPCs or model requests.
    """
    config = agent.config.get('collaboration_evolution') or {}
    if agent.mode != 'suz' or config.get('workflow') is None:
        return {'status': 'disabled'}
    _require(hook == 'before_solver', 'unsupported hook')
    run_id, frame_id = None, None
    seen_tokens = set()
    roles_executed = 0
    try:
        state = agent.bridge.call('workflow_start', value={'hook': hook})
        _require(isinstance(state, dict), 'invalid start response')
        agent._audit('workflow_host_start', copy.deepcopy(state))
        if state.get('status') == 'disabled':
            return state
        if state.get('status') == 'done':
            _require(state.get('outcome') in {'completed', 'aborted'}, 'missing workflow outcome')
            agent._audit('workflow_host_end', {**state, 'role_operations': 0})
            return state
        _require(config.get('mode') == 'enforce', 'shadow workflow requested live role work')
        _require(state.get('status') == 'ready', 'expected ready start')
        run_id, frame_id = state.get('run_id'), state.get('frame_id')
        _require(isinstance(run_id, str) and bool(run_id), 'missing run identity')
        _require(isinstance(frame_id, str) and re.fullmatch(r'F\d+', frame_id), 'missing frame identity')
        identity = {'run_id': run_id, 'frame_id': frame_id}
        # An extra iteration obtains the terminal state after the last permitted
        # role. Internal branch/retrieval step limits live in the controller.
        for _ in range(MAX_ROLE_OPERATIONS + 1):
            state = agent.bridge.call('workflow_next', value=identity)
            _require(isinstance(state, dict), 'invalid next response')
            if state.get('status') == 'done':
                _require(state.get('outcome') in {'completed', 'aborted'}, 'missing workflow outcome')
                agent._audit('workflow_host_end', {**identity, **state, 'role_operations': roles_executed})
                return state
            _require(state.get('status') == 'operation', 'expected operation or done')
            _require(state.get('run_id') == run_id and state.get('frame_id') == frame_id,
                     'operation identity changed')
            token, operation = state.get('token'), state.get('operation')
            _require(isinstance(token, str) and bool(token) and token not in seen_tokens,
                     'missing or replayed operation token')
            _require(roles_executed < MAX_ROLE_OPERATIONS, 'role operation limit exceeded')
            _require(isinstance(operation, dict) and operation.get('type') == 'role', 'unsupported operation')
            _require(operation.get('role') in ROLES, 'unsupported role')
            _require(type(operation.get('retry_after_retrieval')) is bool, 'invalid retry admission')
            evidence = operation.get('evidence_ids')
            _require(isinstance(evidence, list) and len(evidence) <= 16 and
                     all(isinstance(item, str) and re.fullmatch(r'E\d+', item) for item in evidence) and
                     len(evidence) == len(set(evidence)), 'invalid retrieved evidence references')
            if operation['retry_after_retrieval']:
                _require(operation['role'] == 'planner' and bool(evidence), 'retry requires retrieved Planner evidence')
            seen_tokens.add(token)
            roles_executed += 1
            audit = {**identity, 'token': token, **copy.deepcopy(operation), 'skipped': False}
            agent._audit('workflow_host_operation', copy.deepcopy(audit))
            # Private metadata authorizes only the controller's bounded retry.
            # _role supplies accepted value and exact context references for audit.
            ok = agent._role(operation['role'], _workflow=audit)
            _require(type(ok) is bool, 'native role returned a non-boolean result')
            agent._audit('workflow_host_role_result', {**audit, 'ok': ok})
            state = agent.bridge.call('workflow_record', value={**identity, 'token': token,
                'ok': ok, 'skipped': bool(audit.get('skipped'))})
            _require(isinstance(state, dict) and state.get('status') in {'ready', 'done'},
                     'invalid record response')
            if state['status'] == 'done':
                _require(state.get('outcome') in {'completed', 'aborted'}, 'missing workflow outcome')
                agent._audit('workflow_host_end', {**identity, **state, 'role_operations': roles_executed})
                return state
        raise ValueError('workflow host protocol: operation loop exhausted')
    except RunStop as exc:
        agent._audit('workflow_host_error', {'run_id': run_id, 'frame_id': frame_id,
            'reason': str(exc), 'outcome': 'aborted', 'replay_allowed': False})
        raise
    except (ValueError, TypeError, KeyError) as exc:
        agent._audit('workflow_host_error', {'run_id': run_id, 'frame_id': frame_id,
            'reason': str(exc), 'outcome': 'aborted', 'replay_allowed': False})
        raise RunStop(str(exc)) from exc
