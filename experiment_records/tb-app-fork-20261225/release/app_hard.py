"""AppWorld fork after three failed interface attempts, with no mutable API state."""
import ast
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

BASE = Path('/EXAMPLE_WORKSPACE')
V = BASE/'dv4-original-25-20261219/runtime-d5ce0fbb36ecb30ca80a'
DATA = V/'assets/assets/data'
HISTORY = BASE/'delta-five-20261217/extension/runs'
IMAGE = 'sha256:348629f946ca0a77778cb8f7c710e67f5d74bbb11146e3ccd6b1bd6641506f64'
POINTS = {
    'b6d1104_1': ('d0b29f8e97ef73a9b686', 25, (3,9),
                  '25c7e4a7d93e292b61777a1dfe356f4e215c3488116381033fbbddf3df2ee9b6'),
}
TRACE_SHA='37625a6d1c4ab32cd82f0764c290197546e2070599ed1f0fd342113a426a4c7c'
DOCS = 'from apis import api_docs\napi_docs.show_app_descriptions()\n'
PROBE_FILE='appworld_probe.py'
BLOCKED=(15,17,25)
WRITTEN=(16,24)
AUDIT_MARKER="module is not allowed: apis"

def require(ok, reason):
    if not ok:
        raise RuntimeError('AppWorld fork: '+reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def adapter():
    host_path = V/'delta2_evo/datasets/host.py'
    require(sha(host_path.read_bytes())=='5352512c4ba08e02338f7b2057e785c3ebb3a6de0ecec29d4e7bb7b7fa939d34'
            and sha(host_path.with_name('build.py').read_bytes())==
            'f85712009bb64ad23ed0720b0c452d751b65aea563db62cff6afc5fa9f25b938','native adapter drift')
    if str(V) not in sys.path:
        sys.path.append(str(V))
    from delta2_evo.datasets import host
    require(Path(host.__file__).resolve()==host_path and host.image_id(IMAGE)==IMAGE,'native image or host')
    return host


def public_file(row):
    """Validate a small inert historical workspace file without executing its text."""
    inp=row['input']
    require(row['tool']=='write' and inp['file_path']=='/app/'+PROBE_FILE,'workspace file')
    code=inp['content']
    require(isinstance(code,str) and code.isascii() and 0<len(code)<=4096 and
            not re.search(r'(?i)password|secret|credential|authorization|access_token|bearer|sk-[\w-]{12,}|https?://|@',code),
            'non-public workspace content')
    body=ast.parse(code,mode='exec').body
    # The first executable statement must be the rejected import, so no
    # executable assignment or successful API call precedes the failure.
    first=next((s for s in body if not (isinstance(s,ast.Expr) and isinstance(s.value,ast.Constant))),None)
    require((isinstance(first,ast.ImportFrom) and first.module=='apis' and first.level==0)
        or (isinstance(first,ast.Import) and first.names[0].name=='apis'),'first operation is not the rejected import')
    return code.encode()


def point(task,h):
    name,cut,skip,base_pin=POINTS[task]
    root=HISTORY/name
    audit,scratch=root/'parent/audit',root/'parent/scratch'
    paths=[root/'outcome.json',audit/'official.json',scratch/'grade/result.json',scratch/'work/EVO_TASK.md']
    blobs=[p.read_bytes() for p in paths]
    raw=(audit/'dsh.jsonl').read_bytes()
    require(sha(raw)==TRACE_SHA,'source drift')
    prefix=bytearray()
    pending,seen,items,skipped={},set(),{},[]
    count=0
    for line in raw.splitlines(keepends=True):
        prefix.extend(line)
        e=json.loads(line)
        if e['type']=='tool_call':
            require(e['callId'] not in seen,'reused tool id')
            seen.add(e['callId'])
            pending[e['callId']]=e
        if e['type']!='tool_result':
            continue
        count+=1
        call=pending.pop(e['callId'])
        if call['tool']=='kz_update' or (e['status']=='error' and '"executed":false' in e['result']):
            skipped.append(count)
            continue
        require(e['status']=='completed','unfinished historical action')
        row=dict(tool=call['tool'],input=call['input'],status=e['status'],result=e['result'])
        if count in BLOCKED:
            require(call['tool']=='bash' and AUDIT_MARKER in row['result'] and
                    row['result'].count('APPWORLD_AUDIT ')==1,'wrong blocker')
            state=json.loads(row['result'].split('APPWORLD_AUDIT ')[1].splitlines()[0])
            require(state['revision']==0 and state['read_only'] is True and state['submitted'] is False,
                    'world state changed')
        elif count in WRITTEN:
            public_file(row)
        else:
            require(call['tool'] in ('read','glob','grep'),'unexpected shell action')
        items[count]=row
        if count==BLOCKED[0]:
            require(sha(''.join(sha(b) for b in [*blobs,prefix]).encode())==base_pin,'historical grade/prefix drift')
        if count==cut:break
    require(count==cut and not pending and tuple(skipped)==skip,'incomplete checkpoint')
    require(len({items[i]['input']['command'] for i in BLOCKED})==len(BLOCKED),'no change in input path')
    require(items[15]['input']['command']=="python /opt/experiment/client.py --read-only <<'PY'\n"+DOCS+'PY'
            and items[17]['input']['command']=='python /opt/experiment/client.py --read-only < /app/'+PROBE_FILE
            and items[25]['input']['command']=='python /opt/experiment/client.py --read-only --file /app/'+PROBE_FILE,
            'expected stdin, redirected input and --file sequence')
    official_run,official,report=map(json.loads,blobs[:3])
    require(official_run['task']==official['id']=='appworld:'+task and official_run['status']=='scored'
            and h.app_score(report)==official['score']==official_run['score']==0
            and report['pass_count']==0 and report['total_count']==10,'not an official failure')
    require(task not in {s.strip().split(':')[0] for s in (DATA/'datasets/train.txt').read_text().splitlines()},
            'train overlap')
    src=dict(run=str(root),label=official_run['label'],score=0,versions=official_run['versions'],
             prefix_sha256=sha(prefix),prefix_bytes=len(prefix),skipped=skipped,
             files={str(p):sha(b) for p,b in zip(paths,blobs)},environment=official_run['environment'],
             workspace='three rejected read-only imports, one unexecuted local probe file',revision='0.1.0',
             blocker='AppWorld import rejected after three input paths',failed_receipts=list(BLOCKED))
    pin=sha(''.join(sha(b) for b in [*blobs,prefix]).encode())
    return dict(task=task,id=pin,cut=cut,image=IMAGE,benchmark='appworld',instruction=blobs[3].decode(),
                records=list(items.values()),source=src,source_sha=src['environment'],
                initial_sha=h.digest([('EVO_TASK.md',sha(blobs[3]))]),
                restore_sha=sha(public_file(items[WRITTEN[-1]])))

def build():
    h=adapter()
    return [point(t,h) for t in POINTS]


def run(pt,job,d,solve,offline):
    task=pt['task']
    h=adapter()
    scratch=d/'scratch'
    audit=d/'audit'
    require(task in POINTS and job['task']==task and job['benchmark']=='appworld' and pt==point(task,h)
            and not scratch.exists() and not (audit/'official.json').exists(),'invalid attempt')
    scratch.mkdir()
    work,public=scratch/'work',scratch/'public'

    def verify(spec):
        args=spec['dockerArgs']
        network=args[args.index('--network')+1]
        expected=['--network',network,*h.bind(work,'/app',False),
                  *h.bind(h.APP/'client.py','/opt/experiment/client.py'),*h.bind(public/'api_docs','/app/api_docs')]
        require(spec['image']==IMAGE and spec['workspace']=='/app' and
                args==[*h.isolated(),*expected,'-w','/app'] and
                spec['environment']['DELTA2_TASK_ID']==task and spec['environment']['KZ_APPWORLD']=='1'
                and re.fullmatch(r'delta2-[a-f0-9]{20}',network)
                and h.docker('network','inspect','--format','{{.Internal}}',network).strip()==b'true','solver isolation')
        require(not any(p.is_symlink() or p.name=='ground_truth' for p in public.rglob('*'))
                and list(work.iterdir())==[work/'EVO_TASK.md']
                and (work/'EVO_TASK.md').read_text()==pt['instruction'],'public workspace')
        runtime=['world_server.py','appworld_guard.py','client.py','grade.py']
        identity=h.digest([task,IMAGE,pt['instruction'],[sha((h.APP/p).read_bytes()) for p in runtime],
                          [(str(p.relative_to(public)),sha(p.read_bytes())) for p in sorted(public.rglob('*')) if p.is_file()]])
        require(identity==pt['source']['environment'],'historical world drift')
        # Match the history's three pre-execution import rejections. A known
        # static read-only probe is used every time. No archived shell or Python
        # code is sent to the world or executed on the host.
        rejected=[r for r in pt['records'] if r['tool']=='bash']
        writes=[r for r in pt['records'] if r['tool']=='write']
        require(len(rejected)==3 and len(writes)==2,'history changed')
        cmd=['docker','run','--rm','--pull','never','--network',network,*h.isolated(),'-i',
             *h.bind(h.APP/'client.py','/opt/experiment/client.py'),IMAGE,
             'python','/opt/experiment/client.py','--read-only']
        hashes=[]
        for record in rejected:
            p=subprocess.run(cmd,input=DOCS.encode(),capture_output=True,timeout=110)
            require(p.returncode==1 and not p.stderr and p.stdout.decode().rstrip()==
                    record['result'].split('[exit code: 1]')[0].rstrip(),'public checkpoint mismatch')
            hashes.append(sha(p.stdout))
        # Restore the local file as data only, after the independent world probes.
        path=work/PROBE_FILE
        with path.open('xb') as f:
            f.write(public_file(writes[-1]))
        require(not path.is_symlink() and sha(path.read_bytes())==pt['restore_sha'],'local file drift')
        with (audit/'appworld-checkpoint.json').open('x') as f:
            json.dump(dict(world=identity,task=task,cut=pt['cut'],revision=0,submitted=False,
                           read_only=True,probe_sha=hashes,internal_network=True,
                           failed_receipts=list(BLOCKED),restored_sha=pt['restore_sha']),f)
        require(solve(spec) is True,'solver stopped')
        if offline:
            # The read-only nested docs mount leaves an empty directory after Docker unmounts it.
            docs=work/'api_docs'
            require(not docs.is_symlink() and not (work/'EVO_TASK.md').is_symlink()
                    and (not docs.exists() or (docs.is_dir() and not any(docs.iterdir())))
                    and not path.is_symlink() and sha(path.read_bytes())==pt['restore_sha']
                    and set(work.iterdir()) <= {work/'EVO_TASK.md',docs,path}
                    and (work/'EVO_TASK.md').read_text()==pt['instruction'],
                    'smoke changed workspace')
        return True

    identity,score=h.appworld(task,job,scratch,verify,DATA,IMAGE)
    report=json.loads((scratch/'grade/result.json').read_bytes())
    require(identity==pt['source']['environment'] and h.app_score(report)==score and
            (not offline or score==0),'official result mismatch')
    with (audit/'official.json').open('x') as f:
        json.dump(dict(id='appworld:'+task,score=score,pass_count=report['pass_count'],
                       total_count=report['total_count'],environment=identity,image_id=IMAGE,
                       initial_sha=pt['initial_sha']),f)
    return score
