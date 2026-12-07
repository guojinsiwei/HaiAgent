"""Select genuine Monitor boundaries by replaying accepted native feedback.

No model client or GUI environment is created. The unchanged baseline must
consume every archived request at the same native input, then yield before a
new observation. Callers should catch ValueError and retain the rejection log.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path


class _ReplayMismatch(BaseException):
    """Bypass the role protocol-repair handlers; a changed input cannot replay."""


def _protocol_rejections(output, frame_id):
    """Bind native rejection events to a later accepted result of the same op.

    Audit event types, operation tokens and native success fields are the only
    classifiers. Model output strings, transport errors and budget stops are
    never inspected. Keep every original rejection record, including unrepaired
    ones; only confirmed repairs contribute a failure-test category.
    """
    source = output / 'agent.jsonl'
    if not source.exists():
        return [], None
    raw = source.read_bytes()
    descriptor = {'path': 'agent.jsonl', 'sha256': hashlib.sha256(raw).hexdigest()}
    active = None
    rejected = []
    for line, data in enumerate(raw.splitlines(), 1):
        if not data.strip():
            continue
        event = json.loads(data)
        if not isinstance(event, dict):
            raise ValueError('invalid native Agent audit event')
        event_type = event.get('event')
        if event_type == 'main_workflow_host_operation':
            active = {'event': event, 'line': line, 'rejections': [], 'validated': None}
        elif event_type in ('role_protocol_rejected', 'solver_protocol_rejected'):
            if (not isinstance(event.get('reason'), str)
                    or type(event.get('attempt')) is not int or event['attempt'] < 0):
                raise ValueError('invalid native protocol-rejection audit fields')
            row = {'line': line, 'event': copy.deepcopy(event), 'repaired': False,
                   'operation': copy.deepcopy(active['event']) if active else None,
                   'repair_confirmation': None}
            rejected.append(row)
            if active and ((event_type == 'role_protocol_rejected'
                            and active['event'].get('type') == 'role'
                            and event.get('role') == active['event'].get('role'))
                           or (event_type == 'solver_protocol_rejected'
                               and active['event'].get('type') == 'solver')):
                active['rejections'].append(row)
                active['validated'] = None
        elif event_type == 'solver_protocol_validated' and active and active['event'].get('type') == 'solver':
            if isinstance(event.get('actions'), list) and event['actions']:
                active['validated'] = {'line': line, 'event': copy.deepcopy(event)}
        elif event_type == 'main_workflow_host_result' and active:
            operation = active['event']
            identity = ('run_id', 'frame_id', 'token', 'type', 'role', 'stage')
            same = all(event.get(key) == operation.get(key) for key in identity)
            complete_identity = all(isinstance(operation.get(key), str) and operation[key]
                                    for key in ('run_id', 'frame_id', 'token'))
            role_success = operation.get('type') == 'role' and event.get('outcome') == 'success'
            solver_success = (operation.get('type') == 'solver' and active['validated'] is not None
                              and event.get('outcome') in ('action', 'done', 'fail'))
            if same and complete_identity and operation.get('frame_id') == frame_id and (role_success or solver_success):
                for row in active['rejections']:
                    row['repaired'] = True
                    row['repair_confirmation'] = {'line': line, 'event': copy.deepcopy(event),
                                                  'solver_validation': active['validated']}
            active = None
    return rejected, descriptor


def sample_baseline(request, output_dir):
    """Return {eligible, kind, expect, accepted_feedback, ...}; save diagnostics.

    ``request`` is an ordinary pinned native main-workflow evaluation request:
    baseline arm, task_level=False, allow_live=True, a genuine frozen fixture.
    ``output_dir`` must be a fresh directory (or an existing empty directory).
    The runtime's ``yz_source`` directory must already be on sys.path.

    Malformed archives, input divergence and incomplete replay raise ValueError.
    A valid replay without a qualifying accepted Monitor report returns
    eligible=False. Native protocol rejection followed by an accepted
    repair also establishes a failure scenario; expected outputs remain the
    accepted Monitor facts. No raw model text is used to assign its category.
    """
    from python.evaluation_runner import validate_request, write_json
    from python.main_workflow_evaluation import prepare_main_input, make_agent, comparable_request
    from python.main_workflow_execution import execute_main_workflow
    from python.runtime import RunStop

    req = copy.deepcopy(request)
    output = Path(output_dir).resolve()
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise ValueError('baseline sampling output must be fresh or empty')
    output.mkdir(parents=True, exist_ok=True)
    req['output_dir'] = str(output)
    validate_request(req)
    if (req['arm'] != 'baseline' or req['task_level'] is not False
            or req['allow_live'] is not True
            or req['case'].get('intervention_scope') != 'main_workflow'):
        raise ValueError('sampling requires a strict live-origin baseline main boundary')
    write_json(output / 'baseline-sampling-request.json', req)
    agent = None
    try:
        prepared = prepare_main_input(req, output)

        class ArchivedReplay:
            testing = True

            def __init__(self):
                self.index = 0

            def complete(self, role, payload):
                prefix = prepared['prefix']
                if self.index >= len(prefix):
                    raise _ReplayMismatch('native baseline requested a new unarchived response')
                row = prefix[self.index]
                if row['role'] != role or comparable_request(row['payload']) != comparable_request(payload):
                    raise _ReplayMismatch('native baseline request differs from archived input')
                self.index += 1
                return row['output']

        replay = ArchivedReplay()
        agent = make_agent(prepared, req, output, replay)
        before = agent.bridge.call('snapshot')
        original_feedback = copy.deepcopy(before.get('feedback', []))
        execute_main_workflow(agent, agent.instruction, prepared['screenshot'])
        after = agent.bridge.call('snapshot')
        if replay.index != len(prepared['prefix']):
            raise _ReplayMismatch('native baseline did not consume the complete archived prefix')
        if (after.get('mainWorkflowExecution', {}).get('status') != 'waiting_observation'
                or not after.get('pendingAction') or after.get('halted')):
            raise _ReplayMismatch('native baseline did not reach the next observation boundary')
        if (after.get('current') != before.get('current') or after.get('step') != before.get('step')):
            raise _ReplayMismatch('baseline replay crossed the frozen observation boundary')
        feedback = after.get('feedback', [])
        if feedback[:len(original_feedback)] != original_feedback:
            raise _ReplayMismatch('baseline replay changed prior feedback')
        added = [{'index': index, 'feedback': copy.deepcopy(row)}
                 for index, row in enumerate(feedback) if index >= len(original_feedback)]
        recent = before.get('recent', [])
        evidence_id = recent[-1] if recent else None
        protocol_rejections, protocol_audit = _protocol_rejections(output, before.get('current'))
        repaired_protocol = any(row['repaired'] for row in protocol_rejections)
        allowed_outcomes = ('effective', 'ineffective', 'pending', 'uncertain') if repaired_protocol else ('effective', 'ineffective')
        matching = [row for row in added
                    if evidence_id is not None and row['feedback'].get('role') == 'monitor'
                    and row['feedback'].get('step') == before.get('step')
                    and isinstance(row['feedback'].get('latest_action'), dict)
                    and row['feedback']['latest_action'].get('evidence_id') == evidence_id
                    and row['feedback']['latest_action'].get('outcome') in allowed_outcomes]
        selected = matching[-1] if matching else None
        write_json(output / 'baseline-protocol-audit.json', {
            'schema_version': 1, 'producer': 'native_baseline_sampling',
            'source': protocol_audit, 'protocol_rejections': protocol_rejections,
        })
        result = {'schema_version': 1, 'producer': 'native_baseline_sampling',
                  'sampler_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  'task_id': before['taskId'], 'frame_id': before['current'],
                  'runtime_sha256': req['runtime_sha256'], 'policy_id': req['version']['policy_id'],
                  'eligible': selected is not None, 'original_request_equivalent': True,
                  'replayed_calls': replay.index, 'model_calls': 0, 'gui_actions': 0,
                  'boundary': 'waiting_observation', 'accepted_feedback': added,
                  'kind': None, 'expect': None, 'failure_reason': None,
                  'protocol_rejections': protocol_rejections, 'protocol_audit': protocol_audit,
                  'reason': 'no_accepted_monitor_latest_action' if selected is None else 'accepted_monitor_latest_action'}
        if selected is not None:
            index = selected['index']
            outcome = selected['feedback']['latest_action']['outcome']
            result['kind'] = 'failure' if outcome == 'ineffective' or repaired_protocol else 'normal'
            if repaired_protocol:
                result['failure_reason'] = 'repaired_protocol_rejection'
            elif outcome == 'ineffective':
                result['failure_reason'] = 'ineffective_action'
            result['expect'] = {'checks': [
                {'path': f'state.feedback.{index}.latest_action.outcome', 'equals': outcome},
                {'path': f'state.feedback.{index}.latest_action.evidence_id', 'equals': evidence_id},
                {'path': 'state.mainWorkflowExecution.status', 'equals': 'waiting_observation'},
            ]}
        write_json(output / 'baseline-final-controller.json', after)
        write_json(output / 'baseline-sampling.json', result)
        return result
    except BaseException as error:
        write_json(output / 'baseline-sampling-rejection.json', {
            'schema_version': 1, 'producer': 'native_baseline_sampling', 'eligible': False,
            'model_calls': 0, 'gui_actions': 0, 'reason': str(error)[:1200],
            'error_type': type(error).__name__,
        })
        if isinstance(error, (_ReplayMismatch, RunStop)):
            raise ValueError(str(error)) from error
        raise
    finally:
        if agent is not None:
            agent.bridge.close()
            agent.bridge = None
