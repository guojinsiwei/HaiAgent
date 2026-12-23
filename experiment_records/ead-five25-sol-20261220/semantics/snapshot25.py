"""Read complete DSH task events. No commands from traces are executed."""
from pathlib import Path
import hashlib,json,re,sys,datetime,collections,os
H=Path.cwd()
MAN=json.loads((H/'campaign.json').read_bytes())
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
def sha(data):return hashlib.sha256(data).hexdigest()
def lines(p):
    if p.is_file():
        with p.open('rb')as f:
            for s in f:
                if s.endswith(b'\n'):yield json.loads(s)
def mask(t):
    s=re.sub(r'(?i)(?:sk-[a-z0-9_-]{9,}|Bearer\s+[\w.:+/=-]+|[\w.-]+@[\w.-]+\.[a-z]{2,}|eyJ[a-zA-Z0-9_.-]{25,}|[A-Za-z0-9+/]{95,}=*)','[redacted]',str(t))
    s=re.sub(r'''(?i)(["']?(?:secret|token|password|password_hash|api_key|access_token|authorization)["']?\s*[:=]\s*)["']?[^,\s}]{2,}''',r'\1[redacted]',s)
    return s
def clip(x,n):
    s=mask(x).strip()
    return s if len(s)<=n else s[:n*2//3]+' [...] '+s[-n//3:]
def extract(j):
    d=H/'runs'/j['id'];audit=d/'audit'
    if not (audit/'dsh.jsonl').exists():return
    success=[r for r in lines(d/'physical.jsonl')if r['event']=='ok']
    solvers=[r for r in success if r['role']=='solver']
    sol=[];actions={};step=0;seq=0;end=False;errors=[]
    for e in lines(audit/'dsh.jsonl'):
        typ=e.get('type')
        if typ=='status' and e.get('phase')=='step_start':
            step+=1;sol.append(dict(i=step,actions=[],text=''))
        if typ=='tool_call':
            arg=e.get('input',{});name=e.get('tool','?')
            if name.startswith('kz_'):continue
            seq+=1
            act=dict(id=seq,step=step,name=name,code=clip(json.dumps(arg,ensure_ascii=False),2100),key=sha(json.dumps([name,{k:v for k,v in arg.items() if k!='description'}],sort_keys=True).encode()),event=e['callId'])
            actions[e['callId']]=act
            sol[-1]['actions'].append(act)
        if typ=='tool_result' and e['callId'] in actions:
            act=actions[e['callId']]
            act.update(status=e['status'],out=clip(e.get('result',''),1300),receipt=sha(str(e.get('result')).encode()))
        if typ=='text' and sol:sol[-1]['text']+=clip(e.get('text',''),300)
        if typ=='final':end=True
        if typ=='error':errors.append(clip(e,150))
    for ix,s in enumerate(sol):
        if ix<len(solvers):
            row=solvers[ix]
            s.update(temperature=row['temperature'],uid=row['uid'],tok=row['tokens'])
        s['actions']=[a for a in s['actions'] if 'out'in a]
    # Limit the working set to steps with an actual response or a completed tool receipt.
    sol=[s for s in sol if 'uid'in s or s['actions']]
    ph=[{k:r.get(k)for k in ('uid','role','step','logical','temperature','requested','returned','version','snapshot','fingerprint','tokens','reasoning_tokens','toolnames','finished')}for r in success]
    return dict(id=j['id'],task=j['task'],arm=j['arm'],steps=sol,final=end,errors=errors,calls=ph,seen=now())
def main():
    os.umask(0o077)
    out=dict(start=now(),experiment=MAN['experiment'],rows=[])
    for j in MAN['schedule']:
        x=extract(j)
        if x:out['rows'].append(x)
    out.update(finish=now())
    with open('semantic-snapshot-'+sys.argv[1]+'.json','x')as f:json.dump(out,f,ensure_ascii=False)
    for r in out['rows']:print(r['task'][:33],r['arm'],len(r['steps']),len([x for x in r['calls']if x['role']=='solver']),sum(len(s['actions'])for s in r['steps']),r['final'])
if __name__=='__main__':main()

