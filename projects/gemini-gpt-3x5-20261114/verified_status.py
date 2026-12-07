"""OSWorld-Verified status from the per-attempt native receipts on this host."""
from collections import Counter, defaultdict
import json
import math
import os
from pathlib import Path
import time

METHODS = ('vlaa-gui', 'agent-s3', 'aflow', 'adas', 'zh-b')
MODEL = 'gpt-6.1-sol'
BENCH = 'osworld_verified'
METRICS = ('started', 'scored', 'success', 'unscored', 'live', 'recent_model',
           'recent_gui', 'recent', 'pending_cleanup')

def read(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (ValueError, OSError):
        return {}

def scan_workers(root):
    workers = {}
    native = root / 'gpt-osworld-verified-20261115'
    for proc in Path('/proc').glob('[0-9]*/cmdline'):
        try:
            args = proc.read_bytes().decode().rstrip('\0').split('\0')
            if not args or 'python' not in Path(args[0]).name:
                continue
            cwd = (proc.parent/'cwd').resolve(strict=True)
            position = next((i for i, a in enumerate(args) if a.endswith('.py')), None)
            if position is None:
                continue
            program = (cwd / args[position]).resolve()
            tail = args[position+1:]
            if program.parent == root and program.name in ('vab.py', 'wz_web.py', 'webgames.py'):
                if program.name == 'webgames.py' and tail[:1] != ['worker']:
                    continue
                if len(tail) < 3 or tail[-3] not in ('gemini','gpt'):
                    continue
                family, method, tid = tail[-3:]
                bench = 'vab' if program.name == 'vab.py' else 'webgames'
                workers[(family,bench,method,tid.replace('/*','-all'))] = int(proc.parent.name)
            if program.parent != native or tail[:1] != ['run']:
                continue
            if program.name in ('fixed_verified.py','candidates_verified.py') and len(tail)==3:
                method, tid = tail[1:]
            elif program.name=='zhb_verified.py' and len(tail)==2:
                method, tid = 'zh-b', tail[1]
            elif program.name=='surf_fixed_case.py' and len(tail) in (2,3):
                method = tail[1]
                # The surf3 native runner holds the exact method/UUID/case.lock until exit.
                locks = []
                for f in (proc.parent/'fd').iterdir():
                    try:
                        target=Path(os.readlink(str(f)))
                    except OSError:
                        continue
                    if target.name=='case.lock':
                        locks.append(target)
                cases = [lock.parent.name for lock in locks
                         if lock.parent.parent == native/'runs'/method]
                if len(cases)!=1:
                    continue
                tid=cases[0]
            else:
                continue
            workers[('gpt', BENCH, method, tid)] = int(proc.parent.name)
        except (ValueError, UnicodeError, OSError, RuntimeError):
            continue
    return workers

def model_time(out,key):
    latest = 0
    events = out/'model-events.jsonl'
    if events.is_file():
        try:
            with events.open(encoding='utf-8') as stream:
                for line in stream:
                    try:
                        e=json.loads(line)
                    except ValueError:
                        continue
                    if e.get('state')=='responded' and e.get('key')==list(key) and e.get('model')==MODEL:
                        latest=max(latest, e.get('at',0))
        except OSError:
            pass
    for path in (out/'requests').glob('*.json'):
        e=read(path)
        if e.get('state')=='responded' and e.get('model')==MODEL:
            latest=max(latest, e.get('ended') or 0)
    return latest

def clean(out,method,binding):
    if (out/'cleanup-error.json').exists():
        return False
    if not binding:
        return read(out/'cleanup.json').get('cleaned') is True
    vm=read(out/'cleanup-verified.json')
    cid=read(out/'container.json').get('id')
    if not cid or vm.get('removed') is not True or vm.get('container_id')!=cid:
        return False
    return (method not in ('aflow','adas') or
            read(out/'sandbox-cleanup-verified.json').get('removed') is True)

def verified(root,workers,now):
    base=root/'gpt-osworld-verified-20261115'
    manifest=read(base/'osworld-verified-test.json')
    held={r['uuid']:r['task_sha256'] for r in manifest.get('heldout',[])}
    groups={m:Counter({k:0 for k in METRICS}) for m in METHODS}
    for method in METHODS:
        c=groups[method]
        for case in (base/'runs'/method).glob('*'):
            tid=case.name
            if tid not in held:
                continue
            key=('gpt', BENCH, method, tid)
            started=completed=pending=alive=recent_model=recent_gui=False
            official=None
            for out in sorted(case.glob('attempt-*')):
                binding=read(out/'binding.json')
                claim=binding or read(out/'claim.json')
                if claim.get('key')!=list(key) or claim.get('task_sha256',claim.get('sha256'))!=held[tid]:
                    continue
                if binding and (binding.get('model')!=MODEL or binding.get('mode')!='run'):
                    continue
                started=True
                result=read(out/'result.json')
                if result:
                    completed=True
                    score=result.get('official_score')
                    if (type(score) in (float,int) and math.isfinite(score) and 0<=score<=1
                            and result.get('status')=='completed' and not result.get('error')):
                        if clean(out,method,binding):
                            if official is None:
                                official=score
                        else:
                            pending=True
                if key not in workers or (binding and binding.get('pid')!=workers[key]) or result:
                    continue
                alive=True
                recent_model |= 0 <= now-model_time(out,key) <= 180
                status=read(out/'status.json')
                recent_gui |= (status.get('phase')=='solving' and status.get('gui_actions',0)>0 and
                               0<=now-status.get('at',0)<=180)
            c.update(started=int(started),scored=int(official is not None),success=int(official==1),
                     unscored=int(completed and official is None),pending_cleanup=int(pending and official is None),
                     live=int(alive),recent_model=int(recent_model),recent_gui=int(recent_gui),
                     recent=int(recent_model and recent_gui))
    return groups,len(held)

