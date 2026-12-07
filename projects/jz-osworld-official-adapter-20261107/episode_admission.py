"""External episode admission; never interrupts an already running episode."""
import collections
import fcntl
import json
import os
from pathlib import Path
import time


def choose(active, waiting, limit):
    if len(active) >= limit or not waiting:return None
    counts=collections.Counter(active.values())
    ordered=sorted(waiting,key=lambda x:(counts[x['arm']]>0,x['created'],x['pid']))
    return ordered[0]['pid']


def enter(root,arm):
    gate=root/'episode-admission';gate.mkdir(exist_ok=True)
    pid=os.getpid()
    while True:
        if (root/'USER-STOP.json').exists() or (root/'MAINTENANCE-HOLD.json').exists():
            raise RuntimeError('user stop/deployment hold while awaiting episode admission')
        with (gate/'lock').open('a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX)
            processes={}
            for proc in Path('/proc').iterdir():
                if not proc.name.isdigit():continue
                try:
                    cmd=proc.joinpath('cmdline').read_bytes().split(b'\0')
                    if b'episode' not in cmd or b'--root' not in cmd:continue
                    if cmd[cmd.index(b'--root')+1].decode()!=str(root):continue
                    processes[int(proc.name)]=cmd[cmd.index(b'--arm')+1].decode()
                except (OSError,ValueError,IndexError):continue
            statepath=gate/'state.json'
            state=json.loads(statepath.read_text()) if statepath.exists() else {'waiting':[]}
            waiting=[x for x in state['waiting'] if x['pid'] in processes]
            if not any(x['pid']==pid for x in waiting):waiting.append({'pid':pid,'arm':arm,'created':time.time()})
            queued={x['pid'] for x in waiting};active={p:a for p,a in processes.items() if p not in queued}
            limit=json.loads((gate/'settings.json').read_text())['max_episodes']
            admitted=choose(active,waiting,limit)==pid
            if admitted:waiting=[x for x in waiting if x['pid']!=pid]
            state={'waiting':waiting,'active_at_check':active,'at':time.time(),'limit':limit}
            tmp=gate/'state.tmp';tmp.write_text(json.dumps(state));tmp.replace(statepath)
            if admitted:return
        time.sleep(.5)
