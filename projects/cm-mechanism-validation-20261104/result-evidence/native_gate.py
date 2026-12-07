"""Local Solver proposal evaluation through native parsing and controller gates.

No GUI code is executed. A controller may record a pending proposal in its own
disposable branch; stop there and never feed a later historical observation.
This module deliberately does not convert DONE/FAIL into terminal acceptance.
"""
from __future__ import annotations
import ast
import copy
import importlib


def enrich_proposal(value, *, route_execution=False, hld_controls=False):
    """Exact deterministic enrichment used by runtime.ControllerBridge.call.

    Import route_actions from the same runtime already on sys.path. Never trust
    caller/model supplied operation traces. Preserve original actions verbatim.
    """
    from python.route_actions import action_operations
    value = dict(value)
    value['objectiveCommand'] = '\n'.join(
        a if a in ('WAIT', 'DONE', 'FAIL') else ast.unparse(ast.parse(a))
        for a in value.get('actions', []))
    if route_execution or hld_controls:
        value['actionOperations'] = action_operations(value.get('actions', []))
    return value


def enrich_rpc(op, kwargs, config):
    """Use in a JSON-line test bridge before sending to the real controller."""
    if op != 'propose' or 'value' not in kwargs:
        return kwargs
    return {**kwargs, 'value': enrich_proposal(
        kwargs['value'], route_execution=config.get('route_execution', False),
        hld_controls=config.get('hld_controls', False))}


def evaluate_solver(agent, adapted_response, bridge):
    """Evaluate the response returned by native agent.call_llm, not raw text.

    native call_llm has already run the first native parser/normalization and any
    bounded repair. We repeat the Official parser as its parent predict normally
    does, then use the exact proposal fields from _hld_prediction_cycle. The
    bridge must point at a fresh disposable frozen-state branch and must support
    snapshot and propose. Enrichment here also makes an unwrapped raw RPC bridge
    safe from accidentally omitting the native operation trace.
    """
    src = importlib.import_module('python.suz_agent')
    cfg = agent.config
    result = {'scope': 'local_solver_proposal', 'gui_actions': 0,
              'task_success': None, 'semantic_correctness': 'not_established',
              'native_parser_passed': False, 'production_gate_passed': None}
    # Normally call_llm raises ControlYield before returning these envelopes.
    # Explicitly preserve that boundary if a caller passes one here anyway.
    if cfg.get('hld_controls'):
        try:
            request = src.control_request(adapted_response)
        except (ValueError, TypeError) as exc:
            return {**result, 'status': 'control_protocol_rejected', 'error': str(exc)}
        if request is not None:
            return {**result, 'status': 'needs_control_continuation',
                    'control_request': request, 'next': 'native ControlYield handling; no GUI proposal scored'}
    try:
        thought, actions, info = src.Official.parse_response_to_cot_and_action(
            adapted_response, agent.screen_size, agent.coordinate_type)
        if actions == ['FAIL'] and 'computer.terminate' not in info.get('original_code', ''):
            raise ValueError('invalid OpenCUA response format')
        src.validate_actions(actions)
    except (ValueError, TypeError, SyntaxError, ZeroDivisionError) as exc:
        return {**result, 'status': 'native_parser_rejected', 'error': str(exc)}
    result.update(native_parser_passed=True, actions=actions, info=info)
    if actions == ['DONE']:
        # Validate only the native deliverable format, not whether its claimed
        # facts hold. Production also requires the complete Critic chain.
        if cfg.get('reliable_evidence'):
            try:
                answer = src.proposed_answer(adapted_response)
                if cfg.get('goal_policy_v061'):
                    src.validate_deliverable(answer, agent.instruction)
                if cfg.get('require_final_answer') and (answer is None or answer['status'] != 'SUCCESS'):
                    raise ValueError('completion requires a valid SUCCESS deliverable')
                result['deliverable_format_passed'] = True
            except (ValueError, TypeError, KeyError) as exc:
                result.update(deliverable_format_passed=False, deliverable_error=str(exc))
        return {**result, 'status': 'needs_critic_completion_chain',
                'next': 'new role boundary; terminal acceptance not evaluated'}
    if actions == ['FAIL']:
        return {**result, 'status': 'needs_failure_review',
                'next': 'new role boundary; irreducible failure not established'}
    proposal = {'actions': actions, 'description': info.get('action', str(actions)),
                'points': src.click_points(actions, agent.screen_size),
                'inspectionAction': src.has_inspection_action(actions),
                'readOnly': src.is_observation_only(actions)}
    proposal = enrich_proposal(proposal, route_execution=cfg.get('route_execution', False),
                               hld_controls=cfg.get('hld_controls', False))
    before = bridge.call('snapshot')
    try:
        gate = bridge.call('propose', value=proposal)
    except (ValueError, TypeError, KeyError) as exc:
        return {**result, 'status': 'native_proposal_rejected',
                'production_gate_passed': False, 'error': str(exc), 'proposal': proposal}
    after = bridge.call('snapshot')
    # No action execution/observation is part of this adapter. Logical dispatch
    # may mutate pendingAction/control bookkeeping; actual evidence cannot grow.
    for key in ('frames', 'transientFrames', 'transitions', 'evidence', 'contextEvolution'):
        if before.get(key) != after.get(key):
            raise AssertionError('local gate unexpectedly changed observation/learning archive: ' + key)
    allowed = gate.get('allowed') is True
    return {**result, 'status': 'proposal_allowed_needs_interaction' if allowed else 'native_proposal_rejected',
            'production_gate_passed': allowed, 'gate': gate, 'proposal': proposal,
            'next': 'stop before any GUI execution or new observation'}
