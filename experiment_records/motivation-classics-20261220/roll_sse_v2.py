"""Strict single-choice SSE. Inspect the whole frame before classifying an ID change."""
import hashlib
import time
from wire import sha,serial
import roll_stream as base

original_validate=base.validate


def info(frame):
    choices=frame.get('choices') or []
    if not isinstance(choices,list) or len(choices)>1:
        raise ValueError('unexpected choice count')
    ch=choices[0] if choices else {}
    if ch.get('index',0)!=0:
        raise ValueError('unexpected choice')
    m=ch.get('delta') or ch.get('message') or {}
    if not isinstance(m,dict) or m.get('role') not in (None,'assistant'):
        raise ValueError('unexpected delta role')
    reason=m.get('reasoning_content') or m.get('reasoning') or m.get('thinking')
    body=m.get('content')
    if body is not None and not isinstance(body,str):
        raise ValueError('nontext content')
    role_only=not any((frame.get('usage'),ch.get('finish_reason'),ch.get('logprobs'),
                       frame.get('error'),reason,body)) and all(
        k=='role' or (k in ('content','reasoning','reasoning_content','thinking','tool_calls','function_call')
                      and v in (None,'',[])) for k,v in m.items())
    return (body or '',reason,dict(assistant=m.get('role')=='assistant',fields=sorted(m)[:12],
            text=len((body or '').encode()),trace=bool(reason),tool=bool(m.get('tool_calls') or m.get('function_call')),
            usage=bool(frame.get('usage')),finish=ch.get('finish_reason'),empty=role_only))


def receive(resp,row,start):
    parts=[]
    trace_digest=hashlib.sha256()
    row.update(frames=0,reasoning_bytes=0,answer_bytes=0,finish_reason=None,first_frames=[],
               id_changes=0,transport_version='sse2')
    last=None
    locked=False
    fields={'model':'returned','model_version':'version','snapshot':'snapshot',
            'model_snapshot':'snapshot','system_fingerprint':'fingerprint','temperature':'echo'}
    for x in base.chunks(resp,row,start):
        if not isinstance(x,dict):
            raise ValueError('unexpected response shape')
        row['frames']+=1
        if x.get('error'):
            err=x['error']
            msg=err.get('message') if isinstance(err,dict) else err
            raise ValueError('provider: '+str(msg)[:220])
        for k,key in fields.items():
            v=x.get(k)
            if v is not None and v!='':
                if row.get(key) is not None and row[key]!=v:
                    raise ValueError('model mismatch' if key=='returned' else 'inconsistent '+key)
                row[key]=v
        part,trace,f=info(x)
        ident=x.get('id')
        if ident is not None and (not isinstance(ident,str) or len(ident)>256):
            raise ValueError('invalid id')
        f['id_hash']=sha(ident.encode())[:16] if ident else None
        f['id_change']=bool(ident and last and ident!=last)
        if len(row['first_frames'])<3:
            row['first_frames'].append(f)
        row['last_frame']=f
        if f['id_change']:
            row['id_changes']+=1
            if not locked and row['id_changes']==1:
                row['empty_prefix_id']=last
            else:
                # Inspect the tail for accounting, but do not deliver mixed text.
                row['unsafe_id_change']=True
        if ident:
            last=ident
            row['completion_id']=ident
        if not f['empty']:
            locked=True
        if f['usage']:
            if row.get('usage') and x['usage']!=row['usage']:
                raise ValueError('contradictory usage')
            row['usage']=x['usage']
        if f['tool']:
            row['invalid_tool']=True
        if trace:
            raw=trace.encode() if isinstance(trace,str) else serial(trace)
            row['reasoning_bytes']+=len(raw)
            trace_digest.update(raw)
        if part:
            if row['finish_reason']:
                raise ValueError('content after finish')
            row.setdefault('first_content_s',round(time.monotonic()-start,3))
            parts.append(part)
            row['answer_bytes']+=f['text']
        if f['finish']:
            if row['finish_reason'] and row['finish_reason']!=f['finish']:
                raise ValueError('inconsistent finish')
            row['finish_reason']=f['finish']
    if row.get('unsafe_id_change'):
        raise ValueError('ID drift after payload or repeated change')
    if not parts and not row['reasoning_bytes'] and not row.get('invalid_tool') and not row.get('usage'):
        raise ValueError('upstream empty stream without usage')
    text=''.join(parts)
    # An upstream timeout may mirror a reasoning stream into a final content
    # frame. Never retain that text as the answer, even if marked "stop".
    if text and row['reasoning_bytes']==row['answer_bytes'] and trace_digest.digest()==hashlib.sha256(text.encode()).digest():
        row['mirrored_reasoning']=True
        if not row.get('usage'):
            raise ValueError('mirrored reasoning without usage')
        return ''
    return text


def transport(api,repair):
    base.receive=receive
    return base.transport(api,repair)
