"""Drain independently running episodes before an immutable step-size handover."""
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

ROOT=Path(__file__).resolve().parent
CONFIG=json.loads((ROOT/'handover.json').read_text())
OLD=Path(CONFIG['old'])

def save(name,value):
    p=ROOT/name;t=p.with_suffix('.tmp');t.write_text(json.dumps(value,indent=2));t.replace(p)

def workers():
    found=[]
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        try:
            argv=(p/'cmdline').read_bytes().split(b'\0');stat=(p/'stat').read_text().split()
            if stat[2]!='Z' and b'--one' in argv and any(a.decode(errors='replace')==str(OLD/CONFIG['entry']) for a in argv):found.append(int(p.name))
        except (FileNotFoundError,ProcessLookupError,PermissionError):pass
    return found

def main():
    until=time.monotonic()+10800
    while workers():
        save('status.json',dict(state='draining_previous_workers',active=len(workers()),at=time.time()))
        if time.monotonic()>until:raise RuntimeError('Worker drain timeout; original results preserved')
        time.sleep(5)
    old_launch=CONFIG['old_launch'];p=Path('/proc')/str(old_launch['pid'])/'stat'
    if p.exists() and p.read_text().split()[21]==old_launch['start']:
        os.kill(old_launch['pid'],signal.SIGTERM);os.kill(old_launch['pid'],signal.SIGCONT)
        for _ in range(40):
            if not p.exists() or p.read_text().split()[2]=='Z':break
            time.sleep(.25)
        else:raise RuntimeError('Old coordinator did not exit')
    plan=json.loads((ROOT/CONFIG['plan']).read_text());mapping={t:i for i,r in enumerate(plan['rounds']) for t in r['train']}
    imported=[]
    for intent in (OLD/'jobs').glob('*.json'):
        job=json.loads(intent.read_text())
        if job.get('split')!='train':raise RuntimeError('Unexpected non-training attempt')
        source=OLD/job['out'];tid=job['task']['id'];destination=f"learning/{job['arm']}/round-{mapping[tid]:02d}/train/{tid}"
        if (source/'container-intent.json').exists():
            receipt=source/'cleanup-verified.json'
            if not receipt.exists() or not json.loads(receipt.read_text()).get('removed'):raise RuntimeError('Unverified old cleanup: '+str(source))
        target=ROOT/destination;target.parent.mkdir(parents=True,exist_ok=True)
        if source.exists():target.symlink_to(source,target_is_directory=True)
        else:target.mkdir()
        newjob=dict(job,out=destination,imported_from=str(source))
        key=hashlib.sha256(destination.encode()).hexdigest()
        with (ROOT/'jobs'/(key+'.json')).open('x') as stream:json.dump(newjob,stream,indent=2)
        imported.append(dict(task=tid,arm=job['arm'],source=str(source),destination=destination,
                             result_sha256=hashlib.sha256((source/'result.json').read_bytes()).hexdigest() if (source/'result.json').exists() else None))
    save('IMPORTED-TRAJECTORIES.json',imported)
    save('HANDOVER-COMPLETE.json',dict(at=time.time(),imported=len(imported),old_coordinator_exited=True))
    argv=[sys.executable,'-Bu',str(ROOT/CONFIG['entry'])]
    save('ACTIVE-ENTRY.json',dict(pid=os.getpid(),argv=argv))
    os.execv(sys.executable,argv)

try:main()
except Exception as exc:
    save('status.json',dict(state='handover_blocked',error=str(exc),at=time.time()))
    raise
