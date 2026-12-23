"""Read-only extraction of matched, scored five-benchmark actions on surf3."""
import collections
import gzip
import hashlib
import json
import re
import sys
from pathlib import Path

B = Path('/mnt/data3/surf3')
F = B/'delta-five-20261217'
D = F/'extension'
SOURCE = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
MODEL = {'1217':'gpt-6.1-terra','1218':'gpt-6.2-sol'}
EP = 'https://api-cn.relaycore.cn/v1/responses'
def read(p):
    return json.loads(p.read_bytes())
def events(p):
    with p.open(encoding='utf-8') as fh:
        for line in fh:
            if line.strip(): yield json.loads(line)
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def collect_candidates():
    source=read(D/'experiment.json')
    seen={}
    for c in list(source['legacy'].values())+source['queue']:
        folder=(F/'core' if c['job'] in source['legacy'] else D)/'runs'/c['job']
        z=read(folder/'outcome.json')
        assert c==read(folder/'assignment.json')
        if z['status']!='scored': continue
        method='delta' if c['label']=='native' else c['label']
        key=c['row']['id']
        prior=seen.setdefault(key,{})
        assert method not in prior
        prior[method]=(folder/'parent/audit',z['score'])
    for key,arms in seen.items():
        if 'delta' not in arms or len(arms)<2: continue
        for method,(a,score) in arms.items():
            yield '1217',key,method,a,score
    assert len(FINAL)==75
    for key,method,folder,score in FINAL:
        a=Path(folder)
        assert a.resolve()==a and a.name=='audit'
        assert a.relative_to(B).parts[0] in {'five25-wire6-20261218','paired-five25-repair-20261218','paired-five25-sol-20261218','swev-delta-r43-20261215','v2-fixed-five25-sol-20261218','v3-five25-sol-20261218'}
        assert method in ['delta','v2','v3']
        yield '1218',key,method,a,score

def sanitize(s,limit):
    s=str(s or '').replace('\x00','')
    s=re.sub(r'-----BEGIN [^-]+-----.*?-----END [^-]+-----','[redacted]',s,flags=re.S)
    s=re.sub(r'(?i)(Bearer\s+|sk-|gh[pousr]_|xox[baprs]-)[A-Za-z0-9._~+/=-]{6,}', '[redacted]',s)
    s=re.sub(r'(?im)^.*(?:\b(?:authorization|api[_-]?key|api[_-]?token|password|passwd|secret|credentials?|access[_-]?token|refresh[_-]?token|auth[_-]?token|cookie|sessionid|apikey|private[_-]?key|bearer|login_token|passcode|client_secret)\b|(?:^|_)(?:API_KEY|TOKEN|PASSWORD)\s*=|\.ssh/).*$','[redacted]',s)
    s=re.sub(r'(?i)https?://[^/\s:@]+:[^/\s@]+@','https://[redacted]@',s)
    s=re.sub(r'\b[\w.+-]+@[\w.-]+\.[a-zA-Z]{2,}\b','[email]',s)
    s=re.sub(r'(?<![A-Za-z0-9])[\w+/=.-]{56,}(?![A-Za-z0-9])','[opaque]',s)
    s=re.sub(r'/(?:mnt/data3/surf3|home/surf3)/[^\s]*','[workspace]',s)
    s=re.sub(r'(?i)\b(kz-|kz_|recuris|delta2|dsh-|hld-)[A-Za-z0-9_\-]*','agent',s)
    s=re.sub(r'(?i)\b(?:dsh|kz|hld|recuris|delta)\b','agent',s)
    if len(s)>limit:
        k=limit*2//3
        return s[:k]+'\n[...]\n'+s[k-limit:]
    return s

def build(batch,key,method,a,score):
    model=MODEL[batch]
    b,task=key.split(':',1)
    pair=f"five-{batch}:{key}"
    pin=read(a/'pair-identity.json')
    m=read(a/'pair-transport.json')
    grade=read(a/'official.json')
    assert pin['task']==key==m['task'] and pin['experiment']==m['experiment']
    assert pin['route']['model']==model and pin['route']['reasoningEffort']=='low'
    if method=='delta':assert pin['source']==SOURCE
    assert grade['id'] in (key,task) and grade['score']==score in (0,1)
    assert m['ok'] and not m['unsettled'] and m['versions']
    assert all(e['requested']==model==e['returned'] and e['endpoint']==EP for e in m['versions'])
    cap=(3000 if b=='swepro' else 7200,400,600,50)
    folder=a.parent.parent
    if folder.parent.name=='runs' and folder.parent.parent.name=='swev-delta-r43-20261215':
        proto=read(folder.parent.parent/'protocol.json')
        f=proto['limit']
        assert tuple(f[k] for k in ('solver_sec','requests','tools','estimated_cny'))==cap
        image=grade['image']
    else:
        c=read(folder/'assignment.json')
        assert c['row']['id']==key and c['experiment']==pin['experiment']
        image=c['row']['image_id']
        cfg=read(folder.parent.parent/'plans'/(b+'.json'))['cfg']
        assert c['row'] in cfg['plan']['validation']
        assert tuple(cfg[k] for k in ('wall','max_requests','max_tools','limit_cny'))==cap
    klog,=(a/'kz').glob('*.jsonl')
    evidence,=(a/'kz').glob('*-evidence')
    calls={}
    turn=0
    for e in events(klog):
        if e['event']=='request_completed' and e['role']=='solver': turn+=1
        if e['event']=='tool_admitted':
            assert e['callId'] not in calls
            calls[e['callId']]=(len(calls)+1,turn or None,e['name'])
    dsh={e['callId']:e for e in events(a/'dsh.jsonl') if e['type']=='tool_call'}
    entries={}
    for p in evidence.glob('E[0-9]*.json'):
        o=read(p)['evidence']; cid=o['callId']
        idx,tn,tool=calls[cid]
        assert tool==o['tool'] and o.get('executed') is True and cid not in entries
        args=o.get('arguments') or dsh.get(cid,{}).get('input') or {}
        cmd=args.get('command') or o.get('command','')
        if tool!='bash' and args:
            cmd=tool+' '+json.dumps({k:v for k,v in args.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
        out=(str(o.get('stdout',''))+'\n'+str(o.get('stderr',''))).strip()
        entries[cid]=dict(n=idx,cmd=sanitize(cmd,1250),out=sanitize(out,1800),turn=tn,tool=tool,exit=o.get('exitCode'),ref=p.stem)
    steps=sorted(entries.values(),key=lambda q:q['n'])
    for i,s in enumerate(steps,1):
        s['n']=i
    missing=collections.Counter(t[2] for k,t in calls.items() if k not in entries)
    result=dict(pair=pair,benchmark=b,task=task,method=method,model=model,score=score,source=str(a),steps=steps)
    manifest=dict(pair=pair,method=method,score=score,source=str(a),source_hash=pin['source'],kz_sha256=sha(klog),image=image,model=model,effort='low',endpoint=EP,solver_seconds=cap[0],requests=400,tools=600,cny=50,solver_decisions=turn,steps=len(steps),omitted=dict(missing))
    return result,manifest

def main():
    output=[];manifest=[];fails=[]
    for c in collect_candidates():
        try:
            row,info=build(*c)
        except Exception as e:
            import traceback
            fails.append((c[0],c[1],c[2],type(e).__name__,traceback.extract_tb(e.__traceback__)[-1].lineno))
            continue
        output.append(row)
        manifest.append(info)
    sys.stdout.buffer.write(gzip.compress(json.dumps([output,manifest,fails],ensure_ascii=False).encode()))
main()
