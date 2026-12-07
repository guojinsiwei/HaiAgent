"""Build the shared RelayCore transport from the verified original V7 guard."""
from hashlib import sha256
from pathlib import Path

ORIGINAL = '630543d208a160e40aa7ef63f3baaa96c663e5781899c13c3765275ce00bc4c3'


def paired_guard(source: bytes) -> bytes:
    if sha256(source).hexdigest() != ORIGINAL:
        raise ValueError('Unexpected input transport SHA-256')
    prior = source.decode('utf-8')
    sentinel = 'let held=null,retryAt=0,reasoningOnlyRecovered=false;'
    boundary = "      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {"
    assert prior.count(sentinel) == prior.count(boundary) == 1
    content = prior.replace(sentinel, 'let held=null,retryAt=0,relayRecoveryUsed=false;')
    start = content.index('      // RelayCore can send an error event after HTTP 200 without final usage.')
    end = content.index(boundary,start)
    content = content[:start] + content[end:]
    recover = """      // The complete response is buffered above, so none of its tools have
      // reached DSH. Recover once for this worker, with a fresh physical lease.
      // Retain all of the uncertain charge. Never execute partial JSON.
      if(url==='https://api.relaycore.cn/v1/messages' && response.status===200 &&
          sse && streamError && kind==='invalid_request' && validation.reason==='provider_error' &&
          totalUsage(usage)===null &&
          !relayRecoveryUsed && attempt+1<maxAttempts && !init?.signal?.aborted) {
        const code=streamError.error?.code??streamError.error?.type??streamError.code;
        const terminal=events.filter(event=>event?.type!=='ping');
        const known=['upstream_reasoning_only','upstream_stream_invalid_tool_arguments','upstream_stream_error'];
        if(known.includes(code) && !decodeSSE(text).malformed && terminal.at(-1)===streamError &&
            terminal.every(event=>event && typeof event.type==='string' && event.type!=='message_stop') &&
            !terminal.some(event=>event.type==='error' && event!==streamError)) {
          await retainUnknown(lease);
          relayRecoveryUsed=true;
          record({event:'relaycore_stream_recovery',code,lease,attempt:attempt+1,tools_delivered:0});
          retryAt=clock()+5000;
          continue;
        }
      }
"""
    return content.replace(boundary, recover + boundary).encode('utf-8')


if __name__ == '__main__':
    import sys
    source = paired_guard(Path(sys.argv[1]).read_bytes())
    Path(sys.argv[2]).write_bytes(source)
    print(sha256(source).hexdigest())
