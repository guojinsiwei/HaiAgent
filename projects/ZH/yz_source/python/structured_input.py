"""Request-only projection; the pinned OpenCUA source and history arrays stay intact."""
import copy
import json


def project_solver_input(payload, guidance, enabled, task_memory_enabled=True):
    data = copy.deepcopy(payload)
    if not enabled and task_memory_enabled:
        return data, None
    if enabled and (not guidance or guidance.get('payload', {}).get('context_management', {}).get('mode') != 'hld_gui'):
        raise ValueError('structured Solver requires its controller context; cannot silently drop history')
    if not task_memory_enabled and (not guidance or 'evidence' not in guidance.get('payload', {})):
        raise ValueError('memory-disabled Solver requires raw controller evidence')
    messages = data.get('messages', [])
    if len(messages) < 2 or messages[-1].get('role') != 'user':
        raise ValueError('unsupported OpenCUA Solver message layout')
    # Keep the original system rules and exact current instruction/screenshot.
    # Executed history remains in controller evidence. Memory-disabled runs also
    # omit upstream assistant narratives when structured context is turned off.
    kept = [m for m in messages[:-1] if m.get('role') == 'system'] + [messages[-1]]
    if not any(m.get('role') == 'system' for m in kept):
        raise ValueError('missing OpenCUA system prompt')
    data['messages'] = kept
    def text_chars(rows):
        return sum(len(m['content']) if isinstance(m.get('content'), str) else
                   sum(len(c.get('text', '')) for c in m.get('content', []) if c.get('type') == 'text')
                   for m in rows)
    stats = {'native_messages_before': len(messages), 'native_messages_after': len(kept),
             'native_text_chars_before': text_chars(messages), 'native_text_chars_after': text_chars(kept),
             'context_payload_chars': len(json.dumps(guidance['payload'], ensure_ascii=False)),
             'memory_ids': [m['id'] for m in guidance['payload'].get('memory', [])],
             'archive_preserved': True,
             'task_memory_enabled': task_memory_enabled}
    return data, stats
