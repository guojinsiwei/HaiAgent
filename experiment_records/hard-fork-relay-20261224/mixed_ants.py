"""Pinned LongCLI Hog branch after repeated, independently probed game-end failures."""
import hashlib
import json
from pathlib import Path
import sys
import yaml

BASE = Path('/EXAMPLE_WORKSPACE')
LIB = BASE/'delta-five-20261217'
HISTORY = BASE/'delta-five-20261217/core/runs/eabbcf7e05904247a0a4'
TASK = 'cs61_fa24_hog'
POINT = '3a18db88ecbfcb4a5d73fa53ec53daa0c5ae36c0917fb63bec0cb92f5d76e871'
PARSER = '02f9c8dba2f3efc423bf6e0ef8bf88a59b52889cf5f649cbef158ff077cc0740'


def require(ok, why):
    if not ok:
        raise RuntimeError('Hog: '+why)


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


CUT=93
RESTORE='28b903027bb1143f63dd58bda512be6d2671ae323aa999fc2a27b1fd28f37184'
SKIP=(8,31,32,33)


def _restore(records):
    # The complete public write at step 40 supersedes all earlier changes.
    # Replay only the three successful literal edits after it, never a recorded command.
    changes=[v for v in records if v['tool'] in ('write','edit') and v['status']=='completed']
    require([v['tool'] for v in changes]==['edit']*3+['write']+['edit']*3 and
            all(v['input']['file_path']=='/app/cs61-hog/hog.py' for v in changes),'write scope')
    source=changes[3]['input']['content']
    for v in changes[4:]:
        arg=v['input']
        require(arg['replace_all'] is False and source.count(arg['old_string'])==1,'ambiguous edit')
        source=source.replace(arg['old_string'],arg['new_string'],1)
    require(sha(source.encode())==RESTORE,'restored source drift')
    return source.encode()


def build():
    a=adapter()
    row=a._row(TASK)
    audit=HISTORY/'parent/audit'
    paths=[HISTORY/'outcome.json', audit/'benchmark-receipt.json', audit/'official.json',
           audit/'verifier/f2p_output.txt', audit/'verifier/f2p_score.json']
    data=[f.read_bytes() for f in paths]
    records,pending,prefix={}, {}, bytearray()
    count=0
    with (audit/'dsh.jsonl').open('rb') as stream:
        for line in stream:
            prefix.extend(line)
            e=json.loads(line)
            if e['type']=='tool_call':
                require(e['callId'] not in pending,'duplicate pending tool')
                pending[e['callId']]=e
            elif e['type']=='tool_result':
                count+=1
                c=pending.pop(e['callId'])
                if count in SKIP:
                    require(c['tool'] in ('kz_update','kz_history'),'internal action drift')
                    continue
                require(c['tool'] in ('read','glob','grep','edit','write','bash') and
                        (e['status']=='completed' or (e['status']=='error' and c['tool'] in ('read','edit'))),
                        'unexpected tool or status')
                records[count]=dict(tool=c['tool'],input=c['input'],status=e['status'],result=e['result'])
                if count==CUT:break
    require(not pending and count==CUT and len(records)==CUT-len(SKIP),'cut not closed')
    require(sha(b''.join(hashlib.sha256(d).digest() for d in [*data,prefix]))==POINT, 'source drift')
    require('got (50, 100), expected (100, 50)' in records[83]['result']
            and 'result (50, 100)' in records[84]['result'] and 'calls [' in records[84]['result']
            and 'plus50 (50, 100)' in records[88]['result']
            and records[CUT]['input']['command'].splitlines()[19]=='assert hog.play(s,s,update=u) == (100,50)'
            and 'line 19, in <module>' in records[CUT]['result'] and 'AssertionError' in records[CUT]['result'],
            'unverified repeated game-end failure')
    records=list(records.values())
    _restore(records)
    out,receipt,official=map(json.loads,data[:3])
    require(out['status']=='scored' and out['task']==receipt['id']==official['id']==row['id']
            and out['score']==receipt['score']==official['score']==0 and receipt['p2p']['score']==1
            and receipt['f2p']==json.loads(data[4]) and receipt['f2p']['is_pass']==0,'grade drift')
    require(row['parser_sha']==PARSER and all(receipt[k]==row[k] for k in ('image_id','revision','source_sha')),
            'historical task drift')
    goal=yaml.safe_load((a._path(TASK)/'task.yaml').read_text())['instruction']
    src=dict(run=str(HISTORY),score=0,label=out['label'],versions=out['versions'],
             revision=row['revision'],prefix_sha256=sha(prefix),prefix_bytes=len(prefix),
             files={str(f):sha(b) for f,b in zip(paths,data)},skipped=list(SKIP),
             workspace='restore cs61-hog/hog.py from public write and three literal edits; omit Python caches',
             blocker='Repeated wrong terminal scores in play',probes=[83,84,88,93])
    return [dict(task=TASK,benchmark='longcli',instruction=goal,id=POINT,cut=CUT,
                 image=row['image_id'],initial_sha=receipt['initial_sha'],records=records,
                 source_sha=row['source_sha'],restore_sha=RESTORE,source=src)]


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
                        'cs61-hog/ok','cs61-hog/tests','cs61-hog/hog.ok')), 'unexpected grader files')
        path=work/'cs61-hog/hog.py'
        require(path.resolve()==path and path.is_file() and path.stat().st_nlink==1,'unsafe restore path')
        path.write_bytes(_restore(pt['records']))
        require(sha(path.read_bytes())==RESTORE,'restore mismatch')
        restored=a.tree(work)
        with (audit/'restored.json').open('x') as f:
            json.dump(dict(point=POINT,base=pt['initial_sha'],source=RESTORE,public_state=restored),f,sort_keys=True)
        result=solve(spec)
        require(result is True and not any(f.is_symlink() or not (f.is_file() or f.is_dir())
                                          for f in work.rglob('*')), 'invalid solver output')
        if offline:
            require(a.tree(work)==restored,'smoke changed workspace')
        return True

    receipt=a.evaluate(row,dict(job,task=row['id']),audit,scratch,verified)
    score=receipt['score']
    require(receipt['initial_sha']==pt['initial_sha'] and score in (0,1) and
            (not offline or score==0), 'unexpected score')
    with (audit/'official.json').open('x') as stream:
        json.dump(receipt,stream,sort_keys=True)
    return int(score)
