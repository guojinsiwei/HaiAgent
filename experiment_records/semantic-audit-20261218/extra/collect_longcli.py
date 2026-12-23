"""Collect observed native actions for the frozen Delta in the historical LongCLI six. No execution or scoring."""
import json,gzip,re,subprocess,hashlib
from pathlib import Path

OUT=Path(__file__).resolve().parent
PROGRAM=r"""
import gzip,hashlib,json,re,sys
from collections import Counter
from pathlib import Path

ROOT=Path('/mnt/data3/surf3/delta-five-20261217')
SOURCE='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
def read(path):return json.loads(path.read_bytes())
def sha(data):return hashlib.sha256(data).hexdigest()
def events(path):return (json.loads(line) for line in path.open(encoding='utf8') if line.strip())
def sanitize(x):
    x=str(x or '')
    x=re.sub(r'(?i)(Bearer\s+|sk-)[A-Za-z0-9._\-]{10,}', '[redacted]',x)
    x=re.sub(r'(?i)(\b(?:api[_-]?key|password|authorization|passwd|secret[_-]?key|access[_-]?token)\s*[=:]\s*)[^\s,;]+',r'\1[redacted]',x)
    x=re.sub(r'(?i)https?://[^/\s:@]+:[^/\s@]+@','https://[redacted]@',x)
    x=re.sub(r'[A-Za-z0-9+/=]{120,}', '[binary]',x)
    x=re.sub(r'(?i)\b(kz-|kz_|recuris|delta2|dsh-|hld-)[A-Za-z0-9_\-]*','agent',x)
    x=re.sub(r'(?i)\b(?:dsh|kz|hld|recuris|delta)\b','agent',x)
    x=re.sub(r'/(?:mnt/data3/surf3|home/surf3)/[^\s]*','[workspace]',x)
    return x if len(x)<=2000 else x[:1270]+'\n[...]\n'+x[-720:]

rows=[];manifest=[]
plans=[read(ROOT/n/'plans/longcli.json') for n in ['core','extension']]
assert plans[0]==plans[1]
plan=plans[0]
cfg=plan['cfg']
for job in plan['jobs']:
    if job['label']!='native':continue
    d,=[ROOT/s/'runs'/job['job'] for s in ['core','extension'] if (ROOT/s/'runs'/job['job']/'assignment.json').is_file()]
    assert read(d/'assignment.json')==job
    a=d/'parent/audit'
    task=job['row']['task']
    outcome=read(d/'outcome.json')
    ident=read(a/'pair-identity.json')
    assert ident['source']==SOURCE and outcome['job']==job['job']
    assert sha(json.dumps(ident['files'],sort_keys=True,separators=(',',':')).encode())==SOURCE
    ok=outcome['status']=='scored'
    if ok:assert (a/'official.json').exists() and outcome['score'] in [0,1] and read(a/'official.json')['score']==outcome['score']
    else:assert outcome['status']=='error' and not (a/'official.json').exists()
    klog,=(a/'kz').glob('*.jsonl')
    evidence,=(a/'kz').glob('*-evidence')
    admitted=[e for e in events(klog) if e['event']=='tool_admitted']
    meter={e['callId']:(i,e['name']) for i,e in enumerate(admitted,1)}
    assert len(meter)==len(admitted)
    dsh={e['callId']:e for e in events(a/'dsh.jsonl') if e['type']=='tool_call'}
    entries={};h=hashlib.sha256();flags=Counter()
    for p in sorted(evidence.glob('E[0-9]*.json'),key=lambda p:int(p.stem[1:])):
        raw=p.read_bytes()
        h.update(raw)
        o=json.loads(raw)
        event=o['evidence']
        cid=event['callId']
        assert cid in meter and meter[cid][1]==event['tool'] and event.get('executed') is True
        assert cid not in entries and event['tool'] in ('bash','edit','write','grep','glob','read','job_list','job_output','read_image')
        tool=event['tool']
        args=event.get('arguments') or dsh.get(cid,{}).get('input') or {}
        cmd=args.get('command') or event.get('command','')
        if tool!='bash' and args:
            cmd=tool+' '+json.dumps({k:v for k,v in args.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
        result=(str(event.get('stdout',''))+'\n'+str(event.get('stderr',''))).strip()
        if not event.get('complete'):flags['incomplete']+=1
        if event.get('nativeToolError'):flags['native_error']+=1
        if cid not in dsh:flags['nested_native']+=1
        entries[cid]=dict(meter=meter[cid][0],ref=p.stem,tool=tool,cmd=sanitize(cmd),out=sanitize(result),exit=event.get('exitCode'),complete=event.get('complete'))
    for cid,(_,name) in meter.items():
        if cid in entries:continue
        assert name in ('kz_history','kz_update')
        flags['skipped_'+name]+=1
    steps=sorted(entries.values(),key=lambda x:x['meter'])
    for i,x in enumerate(steps,1):x['n']=i
    requests={};status=Counter();ids=Counter();settled=set()
    for e in events(a/'provider-events.jsonl'):
        if e.get('event')=='request':
            requests[e['lease']]=e['role']
            assert e['requested_model']==cfg['model'] and e['endpoint']==cfg['endpoint']
        elif e.get('event')=='llm_identity':
            ids[(requests[e['lease']],e.get('returned_model'),e.get('model_version'),e.get('model_snapshot'),e.get('system_fingerprint'))]+=1
        elif e.get('event')=='response_headers':
            status[str(e.get('status'))]+=1
        elif e.get('event')=='settlement_accepted':
            settled.add(e['lease'])
    rows.append(dict(method='delta',task=task,steps=steps))
    manifest.append(dict(method='delta',task=task,benchmark='LongCLI',trial=str(a.relative_to(ROOT.parent)),source=ident['source'],version=ident['source'][:12],revision=job['row'].get('revision'),image=job['row'].get('image_id'),assignment_sha=sha((d/'assignment.json').read_bytes()),receipt_sha=h.hexdigest(),trace_sha=sha((a/'dsh.jsonl').read_bytes()),kz_sha=sha(klog.read_bytes()),meter=len(meter),n=len(steps),model=cfg['model'],endpoint=cfg['endpoint'],budget={k:cfg[k] for k in ('wall','max_requests','max_tools','limit_cny','effort')},requested={cfg['model']:len(requests)},identities=[[*k,v] for k,v in ids.items()],status=outcome['status'],http=status,settled=len(settled),score=outcome.get('score') if ok else None,engineering_interrupted=not ok,reason=outcome.get('reason') if not ok else None,flags=flags))
assert len(rows)==6
sys.stdout.buffer.write(gzip.compress(json.dumps([rows,manifest],ensure_ascii=False).encode()))
"""
if __name__=='__main__':
    target=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer','surf3-new','python3 -B -']
    raw=subprocess.run(target,input=PROGRAM.encode(),stdout=subprocess.PIPE,timeout=150,check=True)
    rows,manifest=json.loads(gzip.decompress(raw.stdout))
    assert len(rows)==len(manifest)==6
    for r,m in zip(rows,manifest):
        assert r['task']==m['task']
        assert len(r['steps'])==m['n']
        assert not re.search(r'(?i)(Bearer\s+|sk-)[A-Za-z0-9._\-]{10,}',json.dumps(r['steps']))
    (OUT/'traces.jsonl').write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf8')
    (OUT/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n',encoding='utf8')
    print([(m['task'],m['status'],m['n']) for m in manifest])
