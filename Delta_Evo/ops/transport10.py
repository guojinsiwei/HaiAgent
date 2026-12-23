"""R10 recovery overlay. No replay of an outstanding POST or model output."""
import socket
import ssl
import time
import urllib.error
from pathlib import Path


def retry_probe(probe, source, sleep=time.sleep):
    """Only re-attempt the two public IP lookups. Never fail open."""
    for i in range(3):
        try:
            return probe(source)
        except OSError as err:
            cause = getattr(err, 'reason', err)
            if isinstance(err, urllib.error.HTTPError):
                transient = err.code in (408, 429, 500, 502, 503, 504)
            else:
                transient = (isinstance(cause, (socket.gaierror, ConnectionError,
                                                 TimeoutError, ssl.SSLEOFError)) or
                             isinstance(cause, ssl.SSLError) and
                             cause.reason == 'UNEXPECTED_EOF_WHILE_READING')
            if not source or not transient or i == 2:
                raise
            print('retry public route probe', i+1, type(cause).__name__, flush=True)
            sleep(2**(i+1))


def patch(tmp):
    from stream81 import replace_once
    stream = tmp/'infra/pair-stream.mjs'
    guard = tmp/'infra/pair-responses.mjs'
    with stream.open('a') as f:
        f.write('\n'+Path(__file__).with_name('relay_alias10.mjs').read_text())
    replace_once(stream, 'completedStream(response, onBytes=()=>{}) {',
                 'completedStream(response, onBytes=()=>{}, window) {\n  const alias=relayBinding(window);')
    replace_once(stream, 'tools.accept(event);', 'tools.accept(event); alias.observe(event);')
    replace_once(stream, "if(!reject&&conflictingIds)reject='gpt_response_id_changed';",
                 """const binding=!reject&&conflictingIds ? alias.confirm(final,conflictingIds) : undefined;
        if(!reject&&conflictingIds&&!binding)reject='gpt_response_id_changed';""")
    replace_once(stream, 'alignment:reject?undefined:tools.alignment', 'binding,alignment:reject?undefined:tools.alignment')
    replace_once(guard, 'upstream = await proxy.post(', 'const began=Date.now();\n        upstream = await proxy.post(')
    replace_once(guard, 'completedStream(upstream,()=>{chunks++;progress();});',
                 'completedStream(upstream,()=>{chunks++;progress();},{start:began,headers:Date.now()});')
    replace_once(guard, 'tool_issue:result?.toolIssue??undefined,',
                 'relay_binding:result?.binding,tool_issue:result?.toolIssue??undefined,')


def install():
    import stream81
    from engine import gate
    old_adapt = stream81.adapt
    old_probe = gate._ingress_probe
    def adapt(tmp):
        old_adapt(tmp)
        patch(tmp)
    stream81.adapt = adapt
    gate._ingress_probe = lambda source=None: retry_probe(old_probe, source)
