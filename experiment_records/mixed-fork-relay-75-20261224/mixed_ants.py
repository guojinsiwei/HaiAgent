"""Pinned LongCLI Ants branch at a real failing public assertion."""
import hashlib
import json
from pathlib import Path
import sys
import yaml

BASE = Path('/EXAMPLE_WORKSPACE')
LIB = BASE/'delta-five-20261217'
HISTORY = BASE/'v3-five25-sol-20261218/five/runs/b1d7ea1f54fdb9bb7997'
TASK = 'cs61_fa24_ants'
POINT = '20cf2d8fcf8e41239b6174e88f6cb971b550366d3bf45c3058671d017a3cbaba'
PARSER = '02f9c8dba2f3efc423bf6e0ef8bf88a59b52889cf5f649cbef158ff077cc0740'


def require(ok, why):
    if not ok:
        raise RuntimeError('Ants: '+why)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def adapter():
    for name, digest in [
        ('adapter_term.py', '089e2fc91239f959ecb1ee73ff49156d5730f1f0cb16e74ee21d731437938d53'),
        ('adapter_long.py', '8dbc88ecd28c51e093abad93a45f447ce954d168b998c0626bb972882410a314'),
    ]:
        require(sha((LIB/'term'/name).read_bytes()) == digest, 'adapter hash')
    if str(LIB) not in sys.path:
        sys.path.append(str(LIB))
    from term import adapter_long as a, adapter_term as term
    require(Path(a.__file__).resolve()==LIB/'term/adapter_long.py' and
            Path(term.__file__).resolve()==LIB/'term/adapter_term.py', 'adapter path')
    return a


def build():
    a=adapter()
    row=a._row(TASK)
    audit=HISTORY/'parent/audit'
    paths=[HISTORY/'outcome.json', audit/'benchmark-receipt.json', audit/'official.json',
           audit/'verifier/f2p_output.txt', audit/'verifier/f2p_score.json']
    data=[f.read_bytes() for f in paths]
    records, pending, prefix=[], {}, bytearray()
    with (audit/'dsh.jsonl').open('rb') as stream:
        for line in stream:
            prefix.extend(line)
            e=json.loads(line)
            if e['type']=='tool_call':
                pending[e['callId']]=e
            elif e['type']=='tool_result':
                c=pending.pop(e['callId'])
                require(e['status']=='completed' and c['tool']==('bash' if len(records)==15 else 'read'),
                        'unexpected history')
                records.append(dict(tool=c['tool'],input=c['input'],status=e['status'],result=e['result']))
                if len(records)==16:
                    break
    require(not pending and len(records)==16 and 'assert a.entrance is b' in records[-1]['input']['command']
            and 'AssertionError' in records[-1]['result'], 'unexpected checkpoint')
    require(sha(b''.join(hashlib.sha256(d).digest() for d in [*data,prefix]))==POINT, 'source drift')
    out, receipt, official=map(json.loads,data[:3])
    require(out['status']=='scored' and out['task']==receipt['id']==official['id']==row['id']
            and out['score']==receipt['score']==official['score']==0 and receipt['p2p']['score']==1
            and receipt['f2p']==json.loads(data[4]) and receipt['f2p']['is_pass']==0, 'grade drift')
    require(row['parser_sha']==PARSER and all(receipt[k]==row[k] for k in ('image_id','revision','source_sha')),
            'historical task drift')
    goal=yaml.safe_load((a._path(TASK)/'task.yaml').read_text())['instruction']
    src=dict(run=str(HISTORY),score=0,label=out['label'],versions=out['versions'],
             revision=row['revision'],prefix_sha256=sha(prefix),prefix_bytes=len(prefix),
             files={str(f):sha(b) for f,b in zip(paths,data)},workspace='before first edit',
             blocker='Place entrance link assertion failed')
    return [dict(task=TASK,benchmark='longcli',instruction=goal,id=POINT,cut=16,
                 image=row['image_id'],initial_sha=receipt['initial_sha'],records=records,
                 source_sha=row['source_sha'],source=src)]


def run(pt,job,d,solve,offline):
    a=adapter()
    row=a._row(TASK)
    audit=d/'audit'
    scratch=d/'scratch'
    work=scratch/'work'
    require(pt==build()[0] and job['task']==TASK and job['benchmark']=='longcli'
            and not scratch.exists() and not (audit/'official.json').exists(), 'fork identity')

    def verified(spec):
        args=spec['dockerArgs']
        require(spec['image']==pt['image'] and spec['workspace']=='/app' and
                args[args.index('--network')+1]=='none' and a.tree(work)==pt['initial_sha'] and
                (work/'EVO_TASK.md').read_text()==pt['instruction'], 'workspace drift')
        require(not any((work/name).exists() for name in ('solution.sh','tests','run-tests.sh',
                        TASK+'/ok',TASK+'/tests',TASK+'/ants.ok')), 'unexpected grader files')
        result=solve(spec)
        require(result is True and not any(f.is_symlink() or not (f.is_file() or f.is_dir())
                                          for f in work.rglob('*')), 'invalid solver output')
        if offline:
            require(a.tree(work)==pt['initial_sha'], 'smoke changed workspace')
        return True

    receipt=a.evaluate(row,dict(job,task=row['id']),audit,scratch,verified)
    score=receipt['score']
    require(receipt['initial_sha']==pt['initial_sha'] and score in (0,1) and
            (not offline or score==0), 'unexpected score')
    with (audit/'official.json').open('x') as stream:
        json.dump(receipt,stream,sort_keys=True)
    return int(score)
