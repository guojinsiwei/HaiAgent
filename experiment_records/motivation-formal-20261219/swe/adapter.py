"""Stateless read-only views of public Python source from pinned SWE git trees."""
import gzip, hashlib, json, re, shlex
from pathlib import Path
from contextlib import contextmanager
from functools import lru_cache

HERE=Path(__file__).resolve().parent
ACTION_HELP=("Choose exactly ONE read-only action in a Python repository. Never chain commands.\n"
             "To find code, type search followed by one relevant identifier from the task.\n"
             "To list files, type files followed by a short filename fragment.\n"
             "For a file already observed, type grep followed by its exact path and a literal string, "
             "or read followed by its exact path and two line numbers (1-based, at most 30 lines).\n"
             "Use plain text, no shell or regex. If no paths are known, search for a single keyword. "
             "Example for an unrelated task about a checkout function:\nsearch checkout")
def sha(data):return hashlib.sha256(data).hexdigest()
@lru_cache(maxsize=3)
def tree(iid,expected):
    if not re.fullmatch('sha256:[0-9a-f]{64}',iid):raise ValueError('image ID')
    b=(HERE/'trees'/(iid[7:]+'.json.gz')).read_bytes()
    if sha(b)!=expected:raise ValueError('source snapshot changed')
    obj=json.loads(gzip.decompress(b))
    if obj['image_id']!=iid:raise ValueError('image mismatch')
    return obj

class View:
    def __init__(self,item):
        obj=tree(item['image_id'],item['sha256'])
        for k in ['task','commit','tree','benchmark','workdir']:
            if obj[k]!=item[k]:raise ValueError('source drift: '+k)
        self._files=obj['files']
        self._wd=obj['workdir']
    def step(self,action):
        if not isinstance(action,str) or len(action)>360 or '\n' in action:return 'Invalid action: one line only.'
        try:p=shlex.split(action.strip())
        except ValueError:return 'Invalid quoting.'
        if not p:return ACTION_HELP
        if any(x in action for x in ('|',';','&&','`','$(','\r')):
            return 'Invalid action: send just one operation, without shell syntax.'
        def output(lines):
            o=[]
            for n,v in enumerate(lines):
                if n>=30 or sum(map(len,o))>2100:
                    o.append('[truncated]');break
                o.append(v[:290])
            return '\n'.join(o) if o else '(no matches in indexed Python source)'
        def hits(files,needle):
            for path in files:
                for n,line in enumerate(self._files[path].split('\n'),1):
                    if needle in line:yield f'{path}:{n}:{line}'
        op=p[0]
        if op in ('files','search') and len(p)>1:
            q=' '.join(p[1:])
            if not q:return 'Missing literal.'
            if op=='files' and len(p)!=2:return 'Invalid action: files takes one path fragment.'
            if op=='files':return output(k for k in self._files if q in k)
            return output(hits(self._files,q))
        if op in ('grep','read') and len(p)>=3:
            path=p[1].removeprefix(self._wd+'/').removeprefix('./')
            if path not in self._files:return 'Not found in indexed Python source.'
            if op=='grep':return output(hits([path],' '.join(p[2:])))
            if len(p)==4 and all(re.fullmatch(r'\d{1,6}',q) for q in p[2:]):
                start,end=map(int,p[2:])
                if 1<=start<=end and end-start<30:
                    lines=self._files[path].split('\n')
                    return output(f'{n}:{lines[n-1]}' for n in range(start,min(end,len(lines))+1))
        return 'Invalid syntax. '+ACTION_HELP

@contextmanager
def open_branch(item):
    yield View(item)

