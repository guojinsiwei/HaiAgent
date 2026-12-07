"""Decode complete provider JSON/SSE responses; never invent usage or actions."""
import hashlib
import itertools
import json
import time
from pathlib import Path

class ResponseFormatError(ValueError):
    pass

def _events(lines):
    data=[]
    for raw in lines:
        line=raw.decode('utf-8-sig').rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].lstrip(' '))
        elif not line and data:
            yield '\n'.join(data);data=[]
    if data:
        yield '\n'.join(data)

def _sse(lines):
    content=[];reasoning=[];finish=None;usage=None;done=False
    for value in _events(lines):
        if value.strip()=='[DONE]':done=True;break
        chunk=json.loads(value)
        if not isinstance(chunk,dict):raise ResponseFormatError('SSE event must be a JSON object')
        if chunk.get('error'):raise ResponseFormatError('provider returned an SSE error object')
        candidate=chunk.get('usage')
        if isinstance(candidate,dict) and all(isinstance(candidate.get(k),int) and not isinstance(candidate[k],bool) and candidate[k]>=0 for k in ['prompt_tokens','completion_tokens']):
            usage=candidate
        for choice in chunk.get('choices') or []:
            if choice.get('index',0)!=0:raise ResponseFormatError('multiple choices unsupported')
            delta=choice.get('delta') or {}
            if delta.get('tool_calls'):raise ResponseFormatError('unexpected native tool calls')
            for key,target in [('content',content),('reasoning_content',reasoning)]:
                if delta.get(key) is not None:
                    if not isinstance(delta[key],str):raise ResponseFormatError('non-text content delta')
                    target.append(delta[key])
            if choice.get('finish_reason'):finish=choice['finish_reason']
    # A clean HTTP EOF after a final finish and authoritative usage is complete,
    # even if the provider omits the optional transport sentinel.
    if finish is None or usage is None:raise ResponseFormatError('incomplete SSE: finish or complete usage missing; reservation retained')
    return dict(choices=[dict(finish_reason=finish,message=dict(content=''.join(content),reasoning_content=''.join(reasoning)))],usage=usage),done

def read_response(response,deadline,diagnostic=None,secret=''):
    digest=hashlib.sha256();size=0;kind='unknown';sentinel=None
    def checked():
        nonlocal size
        for raw in response:
            if not isinstance(raw,bytes):raise ResponseFormatError('HTTP response iterator must yield bytes')
            size+=len(raw);digest.update(raw)
            if size>16_000_000:raise ResponseFormatError('response exceeds 16MB transport bound')
            if time.monotonic()>deadline:raise ResponseFormatError('request response deadline exceeded')
            yield raw
    lines=checked()
    try:
        first=next(lines,b'')
        while first and not first.strip():first=next(lines,b'')
        if not first:raise ResponseFormatError('empty HTTP response')
        stream=itertools.chain([first],lines)
        leading=first.decode('utf-8-sig').lstrip()
        if leading.startswith(('{','[')):
            kind='json';result=json.loads(b''.join(stream).decode('utf-8-sig'))
            if not isinstance(result,dict) or result.get('error'):raise ResponseFormatError('provider returned JSON error or non-object response')
        else:
            kind='sse';result,sentinel=_sse(stream)
        return result
    except Exception as exc:
        error=(type(exc).__name__+': '+str(exc))[:300]
        if secret:error=error.replace(secret,'[REDACTED]')
        if diagnostic:
            p=Path(diagnostic);p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('a') as out:out.write(json.dumps(dict(time=time.time(),wire_format=kind,bytes=size,sha256=digest.hexdigest(),error=error,credential_recorded=False))+'\n')
        raise ResponseFormatError(error) from None

def read_completion(response,deadline):
    return read_response(response,deadline)
