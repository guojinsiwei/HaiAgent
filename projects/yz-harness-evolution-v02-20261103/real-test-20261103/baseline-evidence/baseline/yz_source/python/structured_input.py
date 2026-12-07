"""Request-only projection; the pinned OpenCUA source and history arrays stay intact."""
import copy
import json


def project_solver_input(payload, guidance, enabled):
    data = copy.deepcopy(payload)
    if not enabled:
        return data, None
    if not guidance or guidance.get('payload', {}).get('context_management', {}).get('mode') != 'hld_gui':
        raise ValueError('structured Solver requires its controller context; cannot silently drop history')
    messages = data.get('messages', [])
    if len(messages) < 2 or messages[-1].get('role') != 'user':
        raise ValueError('unsupported OpenCUA Solver message layout')
    # Keep the original system rules and exact current instruction/screenshot.
    # Executed history is represented by controller evidence and semantic memory.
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
             'archive_preserved': True}
    return data, stats
