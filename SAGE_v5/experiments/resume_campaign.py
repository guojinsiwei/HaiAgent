"""Drain predecessor workers untouched, then start repaired training and evaluation."""
import hashlib
import importlib
import json
import os
from pathlib import Path
import signal
import shutil
import sys
import time

ROOT=Path(__file__).resolve().parent


def write(name, value):
    p=ROOT/name;t=p.with_name(p.name+'.tmp')
    t.write_text(json.dumps(value,indent=2));t.replace(p)


def alive(pid, start, root):
    p=Path('/proc')/str(pid)
    try:
        fields=(p/'stat').read_text().split()
        return fields[21]==str(start) and fields[2]!='Z' and str(root).encode() in (p/'cmdline').read_bytes()
    except FileNotFoundError:return False


def main():
    config=json.loads((ROOT/'deployment.json').read_text())
    previous=Path(config['resume_from'])
    receipt=json.loads((previous/'PROTOCOL-REPAIR-DRAIN.json').read_text())
    deadline=time.monotonic()+10800
    while True:
        if (ROOT/'USER-STOP').exists():raise RuntimeError('Explicit user stop')
        running=[]
        for p in (previous/'workers').glob('*.json'):
            w=json.loads(p.read_text())
            if alive(w['pid'],w['start'],previous):running.append(w['pid'])
        # Proposal subprocesses have no worker receipt; check exact deployment path.
        for p in Path('/proc').iterdir():
            if not p.name.isdigit():continue
            try:argv=(p/'cmdline').read_bytes().split(b'\0')
            except (FileNotFoundError,PermissionError,ProcessLookupError):continue
            if b'--propose' in argv and any(str(previous).encode() in a for a in argv):running.append(int(p.name))
        if not running:break
        write('status.json',dict(state='waiting_for_previous_workers',at=time.time(),workers=running))
        if time.monotonic()>deadline:raise RuntimeError('Drain deadline: inspect existing workers, no replay')
        time.sleep(10)
    pid=receipt['coordinator_pid']
    if alive(pid,receipt['start'],previous):
        fields=(Path('/proc')/str(pid)/'stat').read_text().split()
        if fields[2] not in {'T','t'}:raise RuntimeError('Predecessor dispatch is no longer paused')
        (previous/'USER-STOP').write_text('Retired after worker drain for user-authorized protocol repair. Results retained.\n')
        os.kill(pid,signal.SIGKILL)  # Only the paused coordinator; all paid children have exited.
    write('PREDECESSOR-DRAINED.json',dict(at=time.time(),root=str(previous),coordinator=receipt))
    cache=previous/'resume-training.json'
    manifest=json.loads(cache.read_text()) if cache.exists() else {}
    excluded={}
    for p in (previous/'learning').glob('*/round-*/train/*/grade.json'):
        d=p.parent;grade=json.loads(p.read_text());result=json.loads((d/'result.json').read_text()) if (d/'result.json').exists() else {}
        if (grade.get('status')!='graded' or grade.get('wz7_cleanup_verified') is not True or
            result.get('status') in {'protocol_error','local_limit','model_error','execution_error'} or
            result.get('unknown_usage') or result.get('repair_unknown_usage')):
            excluded[d.name]=dict(source=str(d),status=result.get('status'));manifest.pop(d.name,None);continue
        manifest[d.name]=dict(source=str(d),policy_id=result['graph_id'],
            sha256={n:hashlib.sha256((d/n).read_bytes()).hexdigest() for n in ['result.json','grade.json','events.jsonl']},
            original_comparison_key=result['comparison_key'])
    write('resume-training.json',manifest)
    write('resume-excluded.json',excluded)
    # Preserve a valid existing round-zero proposal, not its old-runtime evaluation.
    for folder in (previous/'search').glob('*/round-00'):
        if (folder/'proposal.json').exists() and (folder/'proposal-input.json').exists():
            target=ROOT/'search'/folder.parent.name/folder.name
            target.mkdir(parents=True,exist_ok=True)
            for name in ['proposal.json','proposal-input.json','proposal-reply.json']:
                path=folder/name
                if path.exists() and not (target/name).exists():shutil.copy2(path,target/name)
            write(str(target.relative_to(ROOT)/'import-provenance.json'),dict(source=str(folder),
                meaning='Existing valid candidate retained; all paired validation rerun under patched runtime'))
    module=importlib.import_module(config['training_entry'].removesuffix('.py'))
    module.main()


if __name__=='__main__':
    try:main()
    except Exception as exc:
        write('status.json',dict(state='blocked',at=time.time(),error=type(exc).__name__,detail=str(exc)))
        raise
