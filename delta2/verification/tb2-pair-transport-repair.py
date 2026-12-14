"""Apply identical, audited transport and wall-limit changes to both TB2 arms."""
from pathlib import Path


def replace_once(data, previous, replacement):
    if data.count(previous) != 1:
        raise ValueError('Frozen runtime patch anchor changed: '+previous[:150])
    return data.replace(previous,replacement,1)


def repair_output_cap(data):
    """Keep a capped tool proposal inside the buffer until a complete retry arrives."""
    if "hold('output_cap','relay_output_cap_exhausted')" in data:
        return data
    data = replace_once(data, 'outputCapRecoveryUsed=false', 'capHints=0')
    start = data.index('      if(!outputCapRecoveryUsed &&')
    end = data.index("      if(kind==='temporary'||!validation.complete)", start)
    return data[:start] + """      const capped = events.some(e=>e.type==='message_delta' && e.delta?.stop_reason==='max_tokens');
      const incompleteTool = validation.reason==='invalid_tool_json' &&
        events.at(-1)?.type==='message_stop' && !decodeSSE(text).malformed;
      if(response.status===200 && !streamError && capped && (validation.complete || incompleteTool)) {
        // Nothing from this response has reached DSH. Reuse only confirmed history.
        if(init?.signal?.aborted)throw init.signal.reason;
        if(attempt+1>=maxAttempts) {
          record({event:'output_cap_exhausted',lease,checkpoint_id:checkpoint.id,tools_delivered:0});
          hold('output_cap','relay_output_cap_exhausted');
          throw Object.assign(Error('relay_output_cap_exhausted'),{code:'RELAY_OUTPUT_CAP_EXHAUSTED'});
        }
        const previous=checkpoint;
        const body=JSON.parse(requestInit.body);
        const last=body.messages?.at(-1);
        if(capHints<2) {
          const hint={type:'text',text:capHints
            ? 'The shorter response also reached the limit. Reduce the next action to its first substep and keep the output minimal.'
            : body.tools?.length
            ? 'Your last response was cut off before delivery. Use the existing tool results. Send one small, complete tool action or a brief final answer.'
            : 'Your last response was cut off before delivery. Give a shorter complete answer in the requested format.'};
          if(last?.role==='user' && (typeof last.content==='string' || Array.isArray(last.content))) {
            last.content=Array.isArray(last.content)?[...last.content,hint]:[{type:'text',text:last.content},hint];
          } else {
            // Preserve an assistant prefill and any tool-result message preceding it.
            body.system=Array.isArray(body.system)?[...body.system,hint]:[body.system,hint.text].filter(Boolean).join('\\n');
          }
          requestInit={...requestInit,body:JSON.stringify(body)};
          checkpoint=checkpointRequest(directory,requestInit.body);
          if(JSON.stringify(checkpoint.toolResults)!==JSON.stringify(previous.toolResults))
            throw Error('relay_recovery_tool_receipt_drift');
          capHints++;
        }
        record({event:'output_cap_recovery',lease,from_checkpoint_id:previous.id,
          checkpoint_id:checkpoint.id,attempt:attempt+1,native_tools:Boolean(body.tools?.length),tools_delivered:0});
        continue;
      }
""" + data[end:]


def repair_guard(data):
    data = repair_output_cap(data)
    data = replace_once(data, "    let checkpoint=checkpointRequest(directory,requestInit.body);",
                        "    let checkpoint=checkpointRequest(directory,requestInit.body);\n"
                        "    let compactToolRetryUsed=false;")
    data = replace_once(data, """          record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:code});
          retryAt=clock()+retryDelay(attempt,5000);""",
        """          if(code==='upstream_stream_invalid_tool_arguments' && !compactToolRetryUsed) {
            const body=JSON.parse(requestInit.body), last=body.messages?.at(-1);
            if(body.tools?.length && last?.role==='user' &&
                (Array.isArray(last.content)||typeof last.content==='string')) {
              const hint={type:'text',text:'Use short, valid JSON tool arguments. Take one small action. Split any long file edit or command across tool calls.'};
              last.content=Array.isArray(last.content)?[...last.content,hint]:[{type:'text',text:last.content},hint];
              const next={...requestInit,body:JSON.stringify(body)};
              const previous=checkpoint;
              const fresh=checkpointRequest(directory,next.body);
              if(JSON.stringify(fresh.toolResults)!==JSON.stringify(previous.toolResults))
                throw Error('relay_recovery_tool_receipt_drift');
              requestInit=next;
              checkpoint=fresh;
              compactToolRetryUsed=true;
              record({event:'relaycore_compact_tool_retry',lease,previous_id:previous.id,
                checkpoint_id:fresh.id,tools_delivered:0,tool_receipts:fresh.toolResults.length});
            }
          }
          record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:code});
          retryAt=clock()+retryDelay(attempt,5000);""")
    return replace_once(data,"""      if(response.status===502 && safeCode(value)==='upstream_stream_empty_output' &&
          totalUsage(usage)===null && attempt+1<maxAttempts && !init?.signal?.aborted) {
        await retainUnknown(lease);
        record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:'upstream_stream_empty_output'});""",
        """      if(url==='https://api.relaycore.cn/v1/messages' && response.status===502 && !sse &&
          totalUsage(usage)===null && attempt+1<maxAttempts && !init?.signal?.aborted) {
        const reason=safeCode(value)==='upstream_stream_empty_output'?'upstream_stream_empty_output':'relaycore_bad_gateway';
        await retainUnknown(lease);
        record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason});""")


def repair_deadline(data):
    return replace_once(data,'  const timer=setTimeout(terminate,seconds*1000);',
                        '  const timer=seconds==null?null:setTimeout(terminate,seconds*1000);')


def repair_overlay(root, guard, deadline):
    for arm in ('hld-new','delta2'):
        overlay = root/'budget-overlay'/arm
        (overlay/'provider-guard.mjs').write_text(guard)
        (overlay/'deadline.mjs').write_text(deadline)
        yaml = overlay/'.runtime/hld-old.patch.yml'
        yaml.write_text(replace_once(yaml.read_text(),'        wallSeconds: 7200\n','        wallSeconds: null\n'))
        runner = overlay/'container-run.mjs'
        fixed = replace_once(runner.read_text(),'solver_seconds:7200,','solver_seconds:null,')
        runner.write_text(replace_once(fixed,'const guard=deadline(child,7200,','const guard=deadline(child,null,'))
