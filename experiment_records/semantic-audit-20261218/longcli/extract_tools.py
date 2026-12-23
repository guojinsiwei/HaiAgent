"""Read only the previously registered CLI action/result files. No command replay."""
from pathlib import Path
import json, hashlib, re, sys, gzip, shlex
from collections import Counter

def digest(b):
    return hashlib.sha256(b).hexdigest()
def js(o):
    return json.dumps(o,ensure_ascii=False,sort_keys=True).encode()
def compact(o):
    return json.dumps(o,ensure_ascii=False,separators=(',',':')).encode()
def sanitize(v):
    s=re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07]*(?:\x07|\x1b\\)','',str(v or ''))
    if re.search(r'(?i)\b(?:[A-Za-z_]*(?:longcli|DSH_|_DSH|_TACO|_LATS|_RECURIS)|OPENAI|apiKey|_api_)[_a-zA-Z]*\b',s):
        return '[environment metadata omitted]'
    s=re.sub(r'(?i)\b(?:sk-[a-z0-9_\-]{8,}|gh[opsu]_[a-z0-9_\-]{12,}|gitlab_token|AKIA[A-Z0-9]{16})\b','[redacted]',s)
    s=re.sub(r'(?i)(?:\b(?:api[_-]?key|access[_-]?token|auth[_-]?token|secret[_-]?key|authorization|password|passwd)\b[\x22\x27]*\s*[=:]\s*|Bearer\s+)[^\s,;]+(?:\s+[A-Za-z0-9._\-]{14,})?','[redacted]',s)
    s=re.sub(r'https?://[^\s\x22\x27<>]+','[url]',s)
    s=re.sub(r'(?i)(?:\b(?:recuris(?:_frozen)?|lats|dsh|taco|delta[_-]?(?:v\d+)?)\b(?=[-_/ ]*(?:agent|tool|result|runner|framework))|\b(?:recuris(?:_frozen)?|lats|dsh|taco)\b|\b(?:deepseek|gpt|claude|gemini|qwen|taotoken|relaycore)[a-z0-9._-]*)','[system]',s)
    s=re.sub(r'(?i)\b(?:official_success|official_score|official_reward|f2p_score|p2p_score|benchmark_score)[^\n]*','[redacted]',s)
    s=re.sub(r'(?i)(?:/mnt/(?:sdb/home/)?lizh639|/home/lizh639|/root/\.ssh|/var/tmp/lizh639|/mnt/data[0-9]/surf3)\S*','[host]',s)
    s=re.sub(r'(?i)\b(?:lizh639|surf3|[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[a-z]{2,})\b','[redacted]',s)
    s=re.sub(r'\b(?:10\.\d+|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d+\.\d+\b','[host]',s)
    s=re.sub(r'[a-zA-Z0-9+/]{64,}=?=?','[blob]',s)
    return s.replace('\x00','').strip()
def clip(s,k):
    return s if len(s)<=k else s[:k*3//5]+'\n[…]\n'+s[-(k*2//5):]
def item(n,c,o,ex,raw=None,incomplete=False):
    cmd,obs=sanitize(c),sanitize(o)
    res=dict(n=int(n),cmd=clip(cmd,1050),out=clip(obs,730),exit=ex,
        cmd_sha=digest(c.encode())[:24],out_sha=digest(o.encode())[:24])
    if len(cmd)>1050:res['cmd_clipped']=True
    if len(obs)>730:res['out_clipped']=True
    if incomplete:res['incomplete']=True
    if raw is not None:
        res.update(before=(raw.get('workspace_before') or '')[:24],after=(raw.get('workspace_after') or '')[:24])
    return res

def command(a):
    argv=a.get('argv') or []
    if len(argv)==3 and argv[1] in ('-lc','-c') and Path(argv[0]).name in ('sh','bash'):s=argv[2]
    else:s=' '.join(shlex.quote(t) for t in argv)
    cwd=a.get('cwd')
    if cwd not in (None,'.','/app',''):s='cd '+shlex.quote(cwd)+' && '+s
    if a.get('stdin'):s+='\n[stdin]\n'+a['stdin']
    return s

def shell_items(job):
    files=sorted((job/'tools').glob('*.json'))
    manifest=[];arr=[]
    for f in files:
        assert f.stem.isdigit() and not f.is_symlink()
        data=f.read_bytes()
        manifest.append(dict(path=str(f),sha256=digest(data)))
        record=json.loads(data)
        a,r=record['action'],record['result']
        o=(r.get('stdout') or '')+('\n[stderr]\n'+r['stderr'] if r.get('stderr') else '')
        arr.append(item(f.stem,command(a),o,r.get('exit_code'),incomplete=bool(r.get('timed_out') or r.get('blocked') or r.get('output_truncated') or r.get('background_output_open'))))
    return arr,digest(js(manifest))

def native_items(file):
    data=file.read_bytes()
    arr=[]
    for line in data.splitlines():
        e=json.loads(line)
        if e.get('event')!='tool_result' or 'workspace_before' not in e:continue
        name,a,r=e['name'],e['arguments'],e['result']
        value=r.get('value') if isinstance(r.get('value'),dict) else {}
        std,err=value.get('stdout') or {},value.get('stderr') or {}
        ex=None if r.get('isError') else 0
        if name=='bash':
            cmd=a.get('command','')
            if a.get('cwd'):cmd='cd '+shlex.quote(a['cwd'])+' && '+cmd
            ex=value.get('exitCode')
            if 'exitCode' in value:out=std.get('text','')+('\n[stderr]\n'+err['text'] if err.get('text') else '')
            else:out='\n'.join(z.get('text','') for z in r.get('content',[]) if z.get('type')=='text')
        else:
            args={k:v for k,v in a.items() if k not in ('description','timeoutMs')}
            cmd=name+' '+json.dumps(args,ensure_ascii=False,sort_keys=True)
            out='\n'.join(z.get('text','') for z in r.get('content',[]) if z.get('type')=='text')
        cut=bool(std.get('truncated') or err.get('truncated') or value.get('timedOut') or value.get('aborted') or (name=='bash' and value.get('kind') not in (None,'foreground')))
        row=item(e['seq'],cmd,out,ex,e,cut)
        if r.get('isError'):row['tool_error']=True
        arr.append(row)
    arr.sort(key=lambda s:s['n'])
    return arr,digest(data)

def collect(spec):
    method=spec['method']
    root=Path(spec['root'])
    if spec.get('local'):
        steps,h=native_items(root/'events.jsonl')
    else:
        assert str(root).startswith(('/mnt/sdb/home/lizh639/longcli-', '/mnt/lizh639/longcli-', '/var/tmp/lizh639-longcli-', '/var/tmp/lizh639-lats-'))
        assert root.name==method+'--'+spec['task'] and root.parent.name=='jobs'
        steps,h=native_items(root/'events.jsonl') if method=='dsh' else shell_items(root)
    assert h==spec['expected'],(spec['task'],method,'not locked',len(steps),h[:15])
    assert len(steps)==spec['n'] and len({s['n'] for s in steps})==len(steps)
    return dict(method=method,task=spec['task'],steps=steps,source_sha=h)

def emit(specs):
    with gzip.GzipFile(fileobj=sys.stdout.buffer,mode='wb',compresslevel=4) as dest:
        for spec in specs:
            dest.write(compact(collect(spec))+b'\n')
