"""Patch a local copy of the frozen provider guard; performs no network or launches."""
import argparse
import hashlib
from pathlib import Path

BASELINE_GUARD = 'cbc41f4bc2189f779cd48c0cc78faa882950d5c9b9baf64ab95c628b85d987e3'


def replace_once(source, old, new):
    if source.count(old) != 1:
        raise ValueError(f'Expected one patch anchor: {old}')
    return source.replace(old, new, 1)


def patch(body):
    if hashlib.sha256(body).hexdigest() != BASELINE_GUARD:
        raise ValueError('Unexpected provider guard source')
    source = replace_once(
        body.decode(),
        "'upstream_stream_invalid_tool_arguments','upstream_stream_error'];",
        "'upstream_stream_invalid_tool_arguments','upstream_stream_error','upstream_stream_empty_output'];",
    )
    before_failure = "      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {"
    return replace_once(source, before_failure, """      const emptyGatewayResponse = response.status===502 && !sse &&
        kind==='temporary' && safeCode(value)==='upstream_stream_empty_output' &&
        value?.error && typeof value.error==='object' && totalUsage(usage)===null;
      if(url==='https://api.relaycore.cn/v1/messages' && emptyGatewayResponse &&
          !relayRecoveryUsed && attempt+1<maxAttempts && !init?.signal?.aborted) {
        await retainUnknown(lease);
        relayRecoveryUsed=true;
        record({event:'relaycore_stream_recovery',code:'upstream_stream_empty_output',
          status:response.status,lease,attempt:attempt+1,tools_delivered:0});
        retryAt=clock()+5000;
        continue;
      }
"""+before_failure).encode()


if __name__=='__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('original',type=Path)
    parser.add_argument('output',type=Path)
    args = parser.parse_args()
    result = patch(args.original.read_bytes())
    with args.output.open('xb') as dest:
        dest.write(result)
    print(hashlib.sha256(result).hexdigest())
