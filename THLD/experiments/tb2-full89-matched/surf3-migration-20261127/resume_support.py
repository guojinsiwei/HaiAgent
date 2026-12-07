"""Adopt live workers by PID/start/argv; never replay an existing attempt."""
from pathlib import Path
import json
def identity(pid,entry):
    try:
        p=Path('/proc')/str(pid);stat=(p/'stat').read_text().split()
        args=(p/'cmdline').read_bytes().split(b'\0')
        if stat[2]=='Z' or str(entry).encode() not in args:return None
        return dict(pid=int(pid),start_ticks=stat[21])
    except (FileNotFoundError,PermissionError,ProcessLookupError):return None
class Adopted:
    def __init__(self,record,entry):self.record=record;self.entry=entry
    def poll(self):return None if identity(self.record['pid'],self.entry)==self.record else 0
def workers(root):
    found={};entry=root/'worker.py'
    for p in Path('/proc').iterdir():
        if not p.name.isdigit():continue
        current=identity(p.name,entry)
        if current is None:continue
        try:
            args=(p/'cmdline').read_bytes().split(b'\0');task=args[args.index(str(entry).encode())+1].decode()
        except (FileNotFoundError,ValueError,IndexError):continue
        assert task not in found,'Duplicate existing worker: '+task
        found[task]=current
    return found
def restore(root,specs,live):
    rows={};pending=[];running={}
    assert set(live)<={s['task'] for s in specs}
    for s in specs:
        task=s['task'];p=root/'state'/f'{task}.json'
        try:state=json.loads(p.read_text())
        except (FileNotFoundError,json.JSONDecodeError):state=None
        if task in live:
            rows[task]=state or dict(task=task,phase='adopted')
            running[task]=Adopted(live[task],root/'worker.py')
        elif state and state.get('phase')=='finished':rows[task]=state
        elif state or (root/'state'/f'{task}.started').exists() or (root/'logs'/f'{task}.log').exists():
            rows[task]=dict(state or {},task=task,phase='finished',engineering_failure='Existing attempt without live worker or terminal receipt; no replay')
        else:rows[task]=dict(task=task,phase='queued');pending.append(s)
    return rows,pending,running
