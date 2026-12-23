"""Projection-only CLI. User actions are parsed as commands, never sent to a shell."""
from contextlib import contextmanager
from pathlib import Path
import hashlib
import json
import re
import shlex

HERE = Path(__file__).resolve().parent
ACTION_HELP = ("Use one read-only command per turn: ls, read FILE FIRST LAST (1-based inclusive), "
               "grep FILE 'literal phrase' (case-insensitive), head -n N FILE, or cat FILE. "
               "Only the listed public files are available. Output is capped at 30 lines/1600 characters. "
               "No shell, writes, execution or pipes.")

def sha(b):
    return hashlib.sha256(b).hexdigest()

class View:
    def __init__(self, files):
        self.files = {name: body.splitlines() for name,body in files.items()}

    def step(self, action):
        if not isinstance(action, str) or len(action)>512 or any(c in action for c in '\r\n\0'):
            return 'ERROR: one command of at most 512 characters.'
        try:
            a=shlex.split(action)
        except ValueError:
            return 'ERROR: invalid quoting.'
        if a in (['ls'],['ls','.'],['ls','-la'],['ls','-l'],['ls','-a']):
            return '\n'.join(f'{name} ({len(lines)} lines)' for name,lines in self.files.items())
        start,end,needle=1,30,None
        if len(a)==4 and a[0]=='read' and a[2].isdecimal() and a[3].isdecimal():
            name,start,end=a[1],int(a[2]),int(a[3])
        elif len(a)==3 and a[0]=='grep' and a[2]:
            name,needle=a[1],a[2].casefold()
            if name not in self.files and a[2] in self.files:
                name,needle=a[2],a[1].casefold()
        elif len(a)==2 and a[0] in ('cat','head'):
            name=a[1]
            if a[0]=='head':end=10
        elif len(a)==4 and a[:2]==['head','-n'] and a[2].isdecimal():
            name,end=a[3],int(a[2])
        elif len(a)==4 and a[:2]==['sed','-n'] and re.fullmatch(r'\d+,\d+p',a[2]):
            name=a[3]
            start,end=map(int,a[2][:-1].split(','))
        else:
            return 'ERROR: unsupported command. '+ACTION_HELP
        name=name.removeprefix('./')
        if name not in self.files:
            return 'ERROR: path not available. Use ls.'
        lines=self.files[name]
        if start<1 or start>len(lines) or end<start:
            return 'ERROR: invalid line range.'
        if needle is not None:
            hits=(i for i,line in enumerate(lines,1) if needle in line.casefold())
        else:
            hits=range(start,min(end,len(lines))+1)
        out=[]
        for i in hits:
            if len(out)==30 or sum(map(len,out))>=1600:
                out.append('[truncated]')
                break
            out.append(f'{i}: {lines[i-1]}')
        body='\n'.join(out) or '(no matches)'
        return body if len(body)<=1600 else body[:1588]+' [truncated]'

@contextmanager
def open_branch(item):
    task=item['task']
    if not re.fullmatch(r'[a-zA-Z0-9_-]+',task):
        raise ValueError('invalid task')
    source=json.loads((HERE/'sources.json').read_bytes())[task]
    data=(HERE/'public'/(task+'.json')).read_bytes()
    if not sha(data)==source['projection_sha256']==item['projection_sha256']:
        raise ValueError('changed public projection')
    fs=json.loads(data)
    if {k:sha(v.encode()) for k,v in fs.items()}!={k:d['sha256'] for k,d in source['public_files'].items()}:
        raise ValueError('changed public source')
    yield View(fs)

