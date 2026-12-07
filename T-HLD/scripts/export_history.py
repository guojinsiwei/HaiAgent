"""Export sanitized observations for offline replay; no remote mutations or model calls."""
import base64
import hashlib
import json
import subprocess
from pathlib import Path

REMOTE = r'''
import os,json,hashlib,re
from pathlib import Path
roots=[Path(x) for x in ROOTS]
out=[]; errors=[]
def redact(text):
    text=re.sub(r'(?im)^([^\n=]*(?:KEY|TOKEN|SECRET|PASSWORD)[^\n=]*=)[^\n]+',r'\1[redacted]',text)
    text=re.sub(r'(?i)(Bearer\s+)[A-Za-z0-9._-]+',r'\1[redacted]',text)
    text=re.sub(r'\bsk-[A-Za-z0-9_-]{16,}', '[redacted]',text)
    return text
for root in roots:
 for base,dirs,files in os.walk(str(root)):
    dirs[:]=[d for d in dirs if d not in ('node_modules','upstream','venv','.venv','npm','evidence','__pycache__','.git')]
    if 'session.v4.jsonl' not in files:continue
    session=Path(base)/'session.v4.jsonl'; td=session.parents[3]
    if not (td/'requests.jsonl').exists():continue
    data=[]
    for i,line in enumerate(session.open(errors='replace')):
        try:data.append(json.loads(line))
        except Exception:errors.append(str(session)+':'+str(i))
    calls={}; steps=[]
    for e in data:
        d=e.get('data') or {}
        if e.get('type')=='tool/call':calls[d['callId']]=d
        if e.get('type')!='tool/result':continue
        m=d.get('message') or {}; cid=m.get('toolCallId') or m.get('source',{}).get('callId')
        call=calls.get(cid,{}); args=call.get('arguments') or '{}'
        try:args=json.loads(args) if isinstance(args,str) else args
        except Exception:args={}
        text='\n'.join(x.get('text','') for x in m.get('content',[]) if x.get('type')=='text')
        exit_code=None; error=False; timeout=False
        try:
            view=json.loads(text)
            if isinstance(view,dict) and view.get('id'):
                exit_code=view.get('exitCode'); error=bool(view.get('isError')); timeout=bool(view.get('timedOut'))
                raw=td/'evidence'/(view['id']+'.json')
                if raw.exists():text=json.loads(raw.read_text())['text']
        except Exception:pass
        # Compact v3 views use @id headers, not the former JSON envelope.
        match=re.match(r'^@([a-f0-9]{16})\s+exit=([?]|-?\d+)([^\n]*)',text)
        if match:
            exit_code=None if match[2]=='?' else int(match[2])
            error=bool(re.search(r'\berror\b',match[3]));timeout=bool(re.search(r'\btimeout\b',match[3]))
            raw=td/'evidence'/(match[1]+'.json')
            if raw.exists():
                record=json.loads(raw.read_text());text=record['text']
        error=error or bool(m.get('isError'))
        def clean(value):
            if isinstance(value,str):return redact(value)
            if isinstance(value,dict):return {k:clean(v) for k,v in value.items()}
            if isinstance(value,list):return [clean(v) for v in value]
            return value
        steps.append(dict(id=cid,tool=call.get('name','unknown'),args=clean(args),
            text=redact(text),exitCode=exit_code,isError=error,timedOut=timeout))
    out.append(dict(source=str(session),session_id=data[0].get('id'),
        session_sha256=hashlib.sha256(session.read_bytes()).hexdigest(),steps=steps))
print(json.dumps(dict(trajectories=out,errors=errors)))
'''

def main():
    old='/mnt/sdb/home/lizh639/'
    jobs=['thld-longcli3-20261125','thld-tb2-failed3-20261125','thld-tb2-retry2-20261125',
          'thld-tb2-regression6-20261126','thld-tb2-regression6b-20261126','thld-tb2-full89-matched-20261126']
    sources=[(['-i','C:/Users/54177/.ssh/cubestudio_notebook','lizh639@172.16.108.236'],[old+j for j in jobs]),
             (['surf3-new'],['/mnt/data3/surf3/thld-tb2-full89-20261127','/mnt/data3/surf3/thld-repair5-20261130'])]
    rows=[];errors=[]
    for ssh,roots in sources:
        code='ROOTS='+repr(roots)+'\n'+REMOTE
        b64=base64.b64encode(code.encode()).decode()
        cmd="python3 -c \"import base64;exec(base64.b64decode('%s'))\""%b64
        r=subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15']+ssh+[cmd],capture_output=True,text=True,encoding='utf-8',timeout=120)
        if r.returncode:raise RuntimeError(r.stderr[-1000:])
        part=json.loads(r.stdout);rows.extend(part['trajectories']);errors.extend(part['errors'])
    target=Path(__file__).resolve().parents[1]/'verification'/'history.json'
    target.parent.mkdir(parents=True,exist_ok=True)
    result=dict(scope='Sanitized historical observations; replay never executes commands or calls a model',trajectories=rows,errors=errors)
    target.write_text(json.dumps(result,ensure_ascii=False),encoding='utf-8')
    print(json.dumps(dict(trajectories=len(rows),steps=sum(len(x['steps']) for x in rows),errors=errors,sha256=hashlib.sha256(target.read_bytes()).hexdigest())))

if __name__=='__main__':main()
