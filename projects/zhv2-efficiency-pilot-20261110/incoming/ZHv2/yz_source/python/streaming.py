"""Strict single-choice SSE assembly; reasoning is never executable content."""
import json
import time

class StreamProviderError(ValueError):
    def __init__(self,detail):
        self.detail=detail if isinstance(detail,dict) else {'message':str(detail)}
        super().__init__('stream provider error')


def read_completion(response, deadline):
    content=[]; reasoning=[]; finish=None; usage=None; size=0; done=False
    data=[]
    def consume(value):
        nonlocal done,finish,usage
        if value=='[DONE]':done=True;return
        chunk=json.loads(value)
        if not isinstance(chunk,dict):raise ValueError('invalid SSE object')
        if chunk.get('error'):raise StreamProviderError(chunk['error'])
        if chunk.get('usage') is not None:usage=chunk['usage']
        for choice in chunk.get('choices',[]):
            if choice.get('index',0)!=0:raise ValueError('multiple choices unsupported')
            delta=choice.get('delta',{})
            if delta.get('tool_calls'):raise ValueError('unexpected native tool calls')
            for key,target in [('content',content),('reasoning_content',reasoning)]:
                if delta.get(key) is not None:
                    if not isinstance(delta[key],str):raise ValueError('invalid text delta')
                    target.append(delta[key])
            if choice.get('finish_reason') is not None:finish=choice['finish_reason']
    for raw in response:
        size+=len(raw)
        if size>16_000_000 or time.monotonic()>deadline:
            raise ValueError('stream resource limit reached')
        line=raw.decode('utf-8').rstrip('\r\n')
        if line.startswith('data:'):
            data.append(line[5:].lstrip());continue
        if line or not data:continue
        consume('\n'.join(data));data=[]
        if done:break
    # Some gateways close after the final DONE line without a second newline.
    # Still require finish + usage + DONE; partial content is never executable.
    if data and not done:consume('\n'.join(data))
    if not done or finish is None or usage is None:
        raise ValueError('incomplete stream; reservation retained')
    return {'choices':[{'finish_reason':finish,'message':{'content':''.join(content),
             'reasoning_content':''.join(reasoning)}}],'usage':usage}
