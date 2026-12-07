"""Apply only transport and budget changes to the previously verified runtime."""
import hashlib
import io
from pathlib import Path
import tarfile


HERE = Path(__file__).resolve().parent
GUARD = 'cbc41f4bc2189f779cd48c0cc78faa882950d5c9b9baf64ab95c628b85d987e3'
SPENDING = '073507f75e1a656b8828f699a93fe16e992003df598c1f1086ce3350483b4794'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def replace(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Pinned source drift at {old[:80]}')
    return text.replace(old,new)


def spending(data):
    assert sha(data) == SPENDING
    text = data.decode()
    return replace(text, "            db.execute('INSERT INTO calls VALUES (?,?,?,?,NULL,?,?)',",
        """            # Each live reservation belongs to one physical request. SQLite holds
            # the write lock across both the admission test and the insertion.
            if db.execute("SELECT count(*) FROM calls WHERE state='reserved'").fetchone()[0] >= 4:
                raise BudgetError('waiting_for_inflight_usage', 409)
            db.execute('INSERT INTO calls VALUES (?,?,?,?,NULL,?,?)',""")


def guard(data):
    assert sha(data) == GUARD
    text = data.decode()
    edits = [
        ("import fs from 'node:fs';",
         "import fs from 'node:fs';\nimport {checkpointRequest, responseIds, retryDelay, verifyContinuation} from './relay-recovery.mjs';"),
        ('let held=null,retryAt=0,relayRecoveryUsed=false;', 'let held=null,retryAt=0;'),
        ('let requestInit=init,jsonCorrections=0;', '''let requestInit=init,jsonCorrections=0;
    let checkpoint=checkpointRequest(directory,requestInit.body);'''),
        ('let lease;try{lease=await budget.reserve(url,requestInit);}', '''verifyContinuation(checkpoint,requestInit.body);
      let lease;try{lease=await budget.reserve(url,requestInit);}'''),
        ("record({event:'request',lease,attempt});", """record({event:'request',lease,attempt,checkpoint_id:checkpoint.id,request_sha256:checkpoint.sha256,
        tool_receipt_count:checkpoint.toolResults.length});"""),
        ("phase='body';const reader=response.body?.getReader(),chunks=[];", """phase='body';
        record({event:'response_headers',lease,checkpoint_id:checkpoint.id,status:response.status,ids:responseIds(response.headers)});
        const reader=response.body?.getReader(),chunks=[];
        let tail=Buffer.alloc(0);"""),
        ("if(Buffer.from(value).includes('message_stop')){", """const boundary=Buffer.concat([tail,Buffer.from(value)]);
          tail=boundary.subarray(Math.max(0,boundary.length-32));
          if(boundary.includes('message_stop')){"""),
        ("const permanent=[errorCode,causeCode]", "controller.abort();\n        const permanent=[errorCode,causeCode]"),
        ("retryAt=clock()+[2000,8000][attempt];continue;", """record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:'transport'});
          retryAt=clock()+retryDelay(attempt);continue;"""),
        ("!relayRecoveryUsed && attempt+1<maxAttempts && !init?.signal?.aborted)", "attempt+1<maxAttempts && !init?.signal?.aborted)"),
        ("const known=['upstream_reasoning_only','upstream_stream_invalid_tool_arguments','upstream_stream_error'];",
         """const known=['upstream_reasoning_only','upstream_stream_invalid_tool_arguments','upstream_stream_error',
          'upstream_stream_read_error','upstream_stream_empty_output'];"""),
        ("relayRecoveryUsed=true;\r\n          record", "record"),
        ("retryAt=clock()+5000;\r\n          continue;", """record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:code});
          retryAt=clock()+retryDelay(attempt,5000);
          continue;"""),
        ("      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {", """      const truncated = response.status===200 && sse && !streamError &&
        validation.reason==='missing_message_stop' && totalUsage(usage)===null;
      if(truncated && attempt+1<maxAttempts && !init?.signal?.aborted) {
        await retainUnknown(lease);
        record({event:'checkpoint_resume',checkpoint_id:checkpoint.id,lease,reason:'missing_message_stop'});
        retryAt=clock()+retryDelay(attempt);
        continue;
      }
      if(['quota','credentials','refusal','invalid_request'].includes(kind)) {"""),
        ("requestInit={...init,body:JSON.stringify(body)};", """requestInit={...init,body:JSON.stringify(body)};
          checkpoint=checkpointRequest(directory,requestInit.body);"""),
    ]
    text=text.replace('\r\n','\n')
    for old,new in edits:
        text=replace(text,old.replace('\r\n','\n'),new)
    return text.encode()


def pack(source, destination):
    changed = {}
    with tarfile.open(source,'r|gz') as src, tarfile.open(str(destination),'w|gz',compresslevel=2) as dst:
        for member in src:
            assert member.name!='kz/relay-recovery.mjs'
            data = src.extractfile(member) if member.isfile() else None
            if member.name=='kz/provider-guard.mjs':
                body=guard(data.read())
                member.size=len(body)
                data=io.BytesIO(body)
                changed[member.name]=sha(body)
            dst.addfile(member,data)
        assert 'kz/provider-guard.mjs' in changed
        body=(HERE/'relay-recovery.mjs').read_bytes()
        member=tarfile.TarInfo('kz/relay-recovery.mjs')
        member.size=len(body)
        dst.addfile(member,io.BytesIO(body))
        changed[member.name]=sha(body)
    return changed
