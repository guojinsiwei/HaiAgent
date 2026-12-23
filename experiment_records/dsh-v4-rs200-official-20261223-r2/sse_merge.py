"""Reassemble one chat completion. The existing DSH client still validates and bills it."""
import json
import time

MAX_BYTES = 8 << 20
FIELDS = {'id':'completion_id', 'model':'returned', 'model_version':'version',
          'system_fingerprint':'fingerprint', 'temperature':'echo',
          'snapshot':'snapshot', 'model_snapshot':'snapshot'}
HEADERS = {'x-model-version':'version', 'x-model-snapshot':'snapshot',
           'x-system-fingerprint':'fingerprint'}


def _check(ok, reason):
    if not ok:
        raise ValueError(reason)


def _frames(resp, row, start, deadline):
    def read(method, size):
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError('wall')
        buf = method(size)
        if deadline is not None and time.monotonic() >= deadline:
            raise TimeoutError('wall')
        row['received_bytes'] += len(buf)
        _check(row['received_bytes'] <= MAX_BYTES, 'oversize body')
        row.setdefault('first_byte_s', round(time.monotonic() - start, 3))
        return buf

    if row['mode'] == 'json':
        yield json.loads(read(resp.read, MAX_BYTES + 1))
        row['done'] = True
        return
    data = []
    while True:
        line = read(resp.readline, MAX_BYTES - row['received_bytes'] + 1)
        _check(line, 'SSE EOF before DONE')
        line = line.rstrip(b'\r\n')
        if line.startswith(b'data:'):
            data.append(line[5:].lstrip())
        elif not line and data:
            body = b'\n'.join(data).strip()
            data.clear()
            if body == b'[DONE]':
                row['done'] = True
                return
            if body:
                yield json.loads(body)


def _tool(calls, fragment, index):
    _check(isinstance(fragment, dict), 'invalid tool delta')
    i = fragment.get('index', index)
    _check(type(i) is int and i >= 0, 'invalid tool index')
    _check(fragment.get('type') in (None, 'function'), 'invalid tool type')
    call = calls.setdefault(i, dict(id=None, name=[], arguments=[]))
    uid = fragment.get('id')
    if uid:
        _check(isinstance(uid, str) and call['id'] in (None, uid), 'inconsistent tool id')
        call['id'] = uid
    fn = fragment.get('function') or {}
    _check(isinstance(fn, dict), 'invalid function')
    for key in ('name', 'arguments'):
        value = fn.get(key)
        if value is not None:
            _check(isinstance(value, str), 'invalid tool fragment')
            call[key].append(value)


def _assemble(calls):
    _check(sorted(calls) == list(range(len(calls))), 'missing tool index')
    result = []
    ids = set()
    for i in range(len(calls)):
        c = calls[i]
        name, args = ''.join(c['name']), ''.join(c['arguments'])
        _check(c['id'] and c['id'] not in ids and name.strip(), 'incomplete tool identity')
        ids.add(c['id'])
        _check(isinstance(json.loads(args), dict), 'invalid tool arguments')
        result.append(dict(id=c['id'], type='function', function=dict(name=name, arguments=args)))
    return result


def receive(resp, row, start, deadline):
    """Use monotonic times. Socket timeouts are set by the caller before sending."""
    for header, key in HEADERS.items():
        value = resp.getheader(header)
        if value:
            row[key] = value
    if getattr(resp, 'status', 200) != 200:
        # Keep the existing HTTP status and error.message classification in deep.py.
        raw = resp.read(MAX_BYTES + 1)
        try:
            x = json.loads(raw) if len(raw) <= MAX_BYTES else {}
        except ValueError:
            x = {}
        if not isinstance(x, dict):
            x = {}
        if not isinstance(x.get('error'), dict):
            x['error'] = dict(message=str(x.get('error') or '')[:180])
        return x

    sse = 'event-stream' in (resp.getheader('content-type') or '').lower()
    row.update(mode='sse' if sse else 'json', frames=0, done=False, received_bytes=0,
               finish_reason=None, reasoning_bytes=0)
    calls, text, trace = {}, [], []
    for x in _frames(resp, row, start, deadline):
        _check(isinstance(x, dict), 'invalid chunk')
        row['frames'] += 1
        for key, field in FIELDS.items():
            value = x.get(key)
            if value is not None and value != '':
                _check(row.get(field) in (None, value),
                       'model mismatch' if field == 'returned' else 'inconsistent ' + field)
                row[field] = value
        if x.get('usage'):
            row['usage'] = x['usage']
        if x.get('error'):
            err = x['error']
            msg = err.get('message') if isinstance(err, dict) else err
            raise ValueError('provider: ' + str(msg)[:220])
        choices = x.get('choices') or []
        _check(isinstance(choices, list) and len(choices) <= 1, 'unexpected choices')
        for ch in choices:
            _check(isinstance(ch, dict) and ch.get('index', 0) == 0, 'unexpected choice')
            _check(not (ch.get('delta') and ch.get('message')), 'ambiguous delta')
            m = ch.get('delta') or ch.get('message') or {}
            _check(isinstance(m, dict) and m.get('role') in (None, 'assistant')
                   and not m.get('function_call'), 'invalid message')
            part = m.get('content') or ''
            reasoning = m.get('reasoning_content') or m.get('reasoning') or m.get('thinking') or ''
            tools = m.get('tool_calls') or []
            _check(isinstance(part, str) and isinstance(reasoning, str)
                   and isinstance(tools, list), 'invalid delta')
            if part or reasoning or tools:
                _check(row['finish_reason'] is None, 'data after finish')
                row.setdefault('first_content_s', round(time.monotonic() - start, 3))
                text.append(part)
                trace.append(reasoning)
                row['reasoning_bytes'] += len(reasoning.encode())
                for i, fragment in enumerate(tools):
                    _tool(calls, fragment, None if 'delta' in ch else i)
            if ch.get('finish_reason'):
                _check(row['finish_reason'] in (None, ch['finish_reason']), 'inconsistent finish')
                row['finish_reason'] = ch['finish_reason']

    _check(row['done'] and row['finish_reason'] in ('stop', 'tool_calls', 'length'), 'not completed')
    _check(row.get('completion_id') and row.get('returned'), 'missing model or completion id')
    _check(isinstance(row.get('usage'), dict) and row['usage'].get('completion_tokens')
           and row['usage'].get('prompt_tokens'), 'missing usage')
    m = dict(role='assistant', content=''.join(text))
    if row['reasoning_bytes']:
        m['reasoning_content'] = ''.join(trace)
    if row['finish_reason'] == 'length':
        # Preserve only for in-memory quality statistics, never deliver partial tools.
        m['content'] += ''.join(''.join(x['arguments']) for x in calls.values())
    elif calls:
        try:
            m['tool_calls'] = _assemble(calls)
        except json.JSONDecodeError as exc:
            # classify only terminal malformed argument JSON; never repair it by guessing a command.
            if row['finish_reason']!='tool_calls':raise
            row['tool_json_error']=dict(message=exc.msg,offset=exc.pos)
            row['invalid_call_names']=[''.join(c['name']) for c in calls.values()]
            ids=[c['id'] for c in calls.values()]
            _check(all(ids) and len(set(ids))==len(ids),'incomplete tool identity')
            m['content'] += ''.join(''.join(c['arguments']) for c in calls.values())
    else:
        _check(row['finish_reason'] == 'stop' and m['content'].strip(), 'empty completion')
    result = {key:row[field] for key, field in FIELDS.items() if row.get(field) is not None}
    result.update(usage=row['usage'], choices=[dict(index=0, message=m, finish_reason=row['finish_reason'])])
    return result
