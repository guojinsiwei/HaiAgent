"""Decode the terminal Solver's deliverable without rewriting its answer.

Text-answer benchmarks use their explicit FINAL_ANSWER channel. A JSON envelope
is a fallback, never a second mandatory answer. No scores or task IDs are used.
"""
import json
import re
from decimal import Decimal

TEXT_BENCHMARKS = {'androidworld', 'visualwebarena'}
TASK_TYPES = {'RETRIEVE', 'NAVIGATE', 'MUTATE'}
STATUSES = {'SUCCESS', 'UNKNOWN_ERROR', 'ACTION_NOT_ALLOWED_ERROR',
            'PERMISSION_DENIED_ERROR', 'NOT_FOUND_ERROR', 'DATA_VALIDATION_ERROR',
            'FAILURE', 'FAIL', 'NOT_FOUND', 'INFEASIBLE'}


def terminal_answer(raw, benchmark='androidworld'):
    # Markers inside executable code are not deliverables. JSON fences remain.
    text = re.sub(r'```(?:python|code|py)\s*\n.*?```', '', raw or '', flags=re.S | re.I)
    lines = re.findall(r'^\s*FINAL_ANSWER:[ \t]*(.+?)[ \t]*$', text, re.M)
    markers = list(re.finditer(r'FINAL_ANSWER_JSON\s*:', text))
    if len(lines) > 1:
        raise ValueError('Ambiguous terminal text answers')
    # An auxiliary envelope must not invalidate the native text channel.
    if lines and benchmark in TEXT_BENCHMARKS:
        return dict(text=lines[0], envelope=None, source='terminal_text',
                    auxiliary_json_present=bool(markers))
    if len(markers) > 1:
        raise ValueError('Ambiguous terminal JSON answers')
    envelope = None
    projected = None
    if markers:
        tail = text[markers[0].end():].lstrip()
        if tail.startswith('```json'):
            tail = tail[len('```json'):].lstrip()
        envelope, _ = json.JSONDecoder().raw_decode(tail)
        precise, _ = json.JSONDecoder(parse_float=Decimal).raw_decode(tail)
        if not isinstance(envelope, dict):
            raise ValueError('Answer envelope must be an object')
        if benchmark == 'webarena_verified':
            return dict(text=None, envelope=envelope, source='terminal_json')
        if envelope.get('task_type') == 'RETRIEVE' and envelope.get('status') == 'SUCCESS':
            values = precise.get('retrieved_data')
            if not isinstance(values, list) or not values:
                raise ValueError('Retrieval requires nonempty answer values')
            if any(isinstance(v, (bool, dict, list)) or v is None for v in values):
                raise ValueError('Text-answer benchmark requires scalar values')
            projected = ', '.join(str(v) for v in values)
    if lines and projected is not None and lines[0] != projected:
        raise ValueError('Conflicting terminal answers')
    return dict(text=lines[0] if lines else projected, envelope=envelope,
                source='terminal_text' if lines else 'terminal_json' if envelope else None)


def completion_answer(raw, benchmark):
    """Candidate for Critic review. A candidate never establishes task success."""
    result = terminal_answer(raw, benchmark)
    if benchmark in TEXT_BENCHMARKS and result['text'] is not None:
        # Preserve the EXACT delivered string, including units, commas and errors.
        return dict(task_type='RETRIEVE', status='SUCCESS', retrieved_data=[result['text']])
    answer = result['envelope']
    if answer is None:
        if benchmark == 'webarena_verified':
            raise ValueError('WebArena-Verified requires its structured terminal answer')
        return None  # GUI-only completion still has to pass the normal Critic.
    if answer.get('task_type') not in TASK_TYPES or answer.get('status') not in STATUSES:
        raise ValueError('Invalid structured answer task_type or status')
    if 'retrieved_data' not in answer:
        raise ValueError('Structured answer missing retrieved_data')
    if answer['status'] != 'SUCCESS':
        raise ValueError('DONE conflicts with an unsuccessful structured answer')
    if answer['task_type'] == 'RETRIEVE' and not isinstance(answer['retrieved_data'], list):
        raise ValueError('Successful retrieval requires answer values')
    if len(json.dumps(answer)) > 20000:
        raise ValueError('Structured answer too long')
    return {key: answer[key] for key in ('task_type', 'status', 'retrieved_data')}


def completion_hint(benchmark, structured_hint):
    if benchmark == 'webarena_verified':
        return structured_hint
    return ('Completion: keep the required GUI termination action. If the task asks '
            'for returned information, put FINAL_ANSWER: followed by the exact requested '
            'answer on one line outside executable code. That is the delivered answer; '
            'keep explanations outside it and follow explicit units and format. '
            'GUI-only tasks need no answer envelope. FINAL_ANSWER_JSON is optional. '
            'Do not repeat completed GUI writes to repair answer packaging. Completion '
            'still requires the usual independent evidence review.')
