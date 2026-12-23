"""Read only the matching archived TB2 trials. Never interpret a logged command."""
from pathlib import Path
import gzip, json, hashlib, subprocess

HERE = Path(__file__).resolve().parent
ARCHIVE = HERE.parents[2]/'reports/hld-recuris-mechanisms-20261022/audit-results.json'

REMOTE = r"""
import gzip, json, hashlib, re, sys
from pathlib import Path
from collections import Counter
from datetime import datetime
from urllib.parse import urlsplit
root = Path('/mnt/sdb/home/lizh639')
allowed = {'tb2-hld-recuris50-20261020','tb2-hld-recuris39-20261021','tb2-hld-recuris39-repair4-20261021'}

def sha(b):
    return hashlib.sha256(b).hexdigest()

def read(p):
    assert p.resolve()==p and p.relative_to(root).parts[0] in allowed
    return p.read_bytes()

def lines(b):
    return [json.loads(s) for s in b.splitlines() if s.strip()]

def instant(t):
    if isinstance(t,(int,float)):
        return float(t)
    return datetime.fromisoformat(t.replace('Z','+00:00')).timestamp()

def provider_metadata(live,meter,req):
    blob=read(live/'provider-events.jsonl')
    records=lines(blob)
    physical=[e for e in records if e['event']=='request']
    settled=[e for e in records if e['event']=='settlement_accepted']
    assert Counter(e['lease'] for e in physical)==Counter(e['lease'] for e in settled)
    assert len({e['lease'] for e in physical})==len(physical)
    starts=[e for e in meter if e['event']=='request']
    ends=[e for e in meter if e['event']=='request_end']
    assert len(starts)==len(ends)
    windows=[(instant(a['time']),instant(b['time']),a) for a,b in zip(starts,ends)]
    assert all(e<=y for (_,e,_),(y,_,_) in zip(windows,windows[1:]))
    http=[(instant(e['time']),e['role']) for e in req]
    rows=[]
    for e in physical:
        stamp=instant(e['time'])
        (a,b,r),=[w for w in windows if w[0]<=stamp<=w[1]]
        (i,role),=[(i,role) for i,(time,role) in enumerate(http,1) if a<=time<=b]
        assert r['role']==role
        rows.append([stamp,r['number'],i,role,e['attempt']])
    assert len({r[2] for r in rows})==len(rows)
    return dict(sha=sha(blob),settled=len(settled),shared_requests=len(starts),
                fields=['epoch_seconds','shared_number','http_ordinal','role','attempt'],requests=rows)

def clean(s):
    s=re.sub(r'(?is)-----BEGIN [^-]*PRIVATE KEY-----.*?(?:-----END [^-]*PRIVATE KEY-----|\Z)','[redacted]',s)
    s=re.sub(r'(?i)\b(?:Bearer\s+|sk-|gh[pousr]_|github_pat_|AKIA)[a-z0-9./_+=-]{8,}', '[redacted]', s)
    s=re.sub(r'(?i)(\b(?:api[_-]?key|authorization|passwd|password|access[_-]?token|secret[_-]?key|client[_-]?secret|cookie)\b["\x27]?\s*[:=]\s*)[^\s,;]+',r'\1[redacted]',s)
    s=re.sub(r'(?i)https?://[^/\s:@]+:[^/\s@]+@','https://[redacted]@',s)
    s=re.sub(r'[A-Za-z0-9+/=]{125,}','[binary]',s)
    s=re.sub(r'(?i)\b(kz-|kz_|recuris|delta2|dsh-|hld-|lizh639)[A-Za-z0-9_\-]*','agent',s)
    return s if len(s)<10000 else s[:6200]+'\n<…>\n'+s[-3500:]

def collect(t,path,digest,score,group,task_sha):
    p=Path(path)
    assert p.parts[-4:]==('agent','live','recuris','events.jsonl')
    trial=p.parents[3]
    top=p.parents[6]
    live=p.parents[1]
    assert top.parent==root and top.name in allowed and re.fullmatch(r'[\w-]+(?:\.[\w-]+)*',t)
    data=read(p)
    assert sha(data)==digest
    events=lines(data)
    resraw=read(trial/'result.json')
    res=json.loads(resraw)
    assert res['task_name']==t and Path(res['config']['task']['path'])==top/'dependencies/official/tasks'/t
    inst=(top/'dependencies/official/tasks'/t/'instruction.md').resolve()
    assert inst.relative_to(root).parts[1:]==('dependencies','official','tasks',t,'instruction.md')
    assert sha(read(inst).decode().replace('\r\n','\n').encode())==task_sha
    score_src={'trial_sha':sha(resraw),'source':'result.json'}
    if t=='torch-pipeline-parallelism':
        assert res['exception_info']['exception_type']=='VerifierTimeoutError'
        rd=top/'infra-repair-20261020/torch-regrade'
        rg=read(rd/'result.json')
        rr=json.loads(rg)
        snap=read(trial/'submission-snapshot.json')
        assert rr['engineering_clean'] and rr['paid_calls']==0 and rr['source_trial']==str(trial)
        assert rr['snapshot_image']==json.loads(snap)['image_id']
        assert rr['reward']==int(read(rd/'verifier/reward.txt').strip())==score
        score_src.update(source=str(rd.relative_to(top)),regrade_sha=sha(rg),snapshot_sha=sha(snap))
    else:
        assert res['verifier_result']['rewards']['reward']==score
    shared=read(live/'shared.jsonl')
    meter=lines(shared)
    dispatch=[e for e in events if e['event']=='tool_dispatch']
    tools={e['callId']:e for e in meter if e['event']=='tool'}
    assert [e['callId'] for e in dispatch]==list(tools)
    assert all(a['time']<=b['time'] for a,b in zip(meter,meter[1:]))
    assert Counter(e['callId'] for e in meter if e['event']=='tool_end')==Counter(list(tools))
    hist=[[e['event'],tools[e['callId']]['number'] if e['event'] in ('tool','tool_end') else e.get('role','')] for e in meter]
    obs={e['callId']:e for e in events if e['event']=='tool_observation'}
    checks={e['callId']:e for e in events if e['event']=='verification_execution_complete'}
    wrapped={}
    for j,e in enumerate(dispatch):
        if e['name']=='recuris_verify':
            inner=dispatch[j+1]
            cid=inner['callId']
            assert inner['name']=='bash' and checks[cid]['goal_id']==e['arguments']['goal_id']
            wrapped[cid]=tools[e['callId']]['number']
    assert set(checks)==set(wrapped)
    flags=Counter()
    steps=[]
    h=hashlib.sha256()
    for j,e in enumerate(dispatch,1):
        cid=e['callId']
        tool=e['name']
        assert tools[cid]['name']==tool and tools[cid]['number']==j
        if tool in ('recuris_verify','recuris_stop'):
            assert cid not in obs
            flags[tool]+=1
            continue
        o=obs[cid]
        ref=o['id']
        assert re.fullmatch(r'E[0-9]+',ref)
        raw=read(p.parent/(ref+'.json'))
        h.update(raw)
        obj=json.loads(raw)
        x,r=obj['receipt'],obj['result']
        assert x['call_id']==cid and x['id']==ref and x['tool']==tool and not x['synthetic']
        assert x['arguments']==e['arguments'] and x['completed']==o['complete']
        assert (x['kind']=='verification')==(cid in checks)
        if cid in checks:
            assert checks[cid]['exit_code']==x['exit_code'] and checks[cid]['goal_id']==x['goal_id']
        if o['isError']:
            assert r['isError'] and not r.get('value') and cid not in checks
            flags['rejected_'+tool]+=1
            continue
        a=x['arguments']
        out=x['output']
        step=dict(n=len(steps)+1,ref=ref,meter=j,tool=tool,exit=x['exit_code'],complete=x['completed'])
        if tool=='bash':
            cmd=a['command']
            v=r['value']
            assert v['kind']=='foreground'
            assert all(v[k]['text'].strip() in out for k in ('stdout','stderr'))
            if not x['completed']:
                flags['incomplete_bash']+=1
                step.update(raw_exit=v['exitCode'],timed_out=v['timedOut'],signal=v['signal'])
            else:
                assert x['exit_code']==v['exitCode']
            if cid in wrapped:
                step['wrapper_meter']=wrapped[cid]
            if v['stdout']['truncated'] or v['stderr']['truncated']:
                step['native_truncation']=True
        else:
            assert tool in ('read','write','edit','grep')
            cmd=tool+' '+json.dumps({k:v for k,v in a.items() if k not in ('description','timeoutMs')},ensure_ascii=False)
        step.update(cmd=clean(cmd),out=clean(out))
        steps.append(step)
    assert len(steps)+sum(v for k,v in flags.items() if k.startswith('rejected_'))==len(obs)
    protocol=read(top/'protocol.json')
    settings=json.loads(protocol)
    req=[e for e in events if e['event']=='http_request']
    info=dict(task=t,method='recuris',score=score,group=group,trial=str(trial.relative_to(root)),score_source=score_src,
              checksum=res['task_checksum'],instruction_sha=task_sha,events_sha=digest,receipt_sha=h.hexdigest(),
              shared_sha=sha(shared),protocol_sha=sha(protocol),model=settings['model'],budget=settings['budget'],
              hosts=Counter(urlsplit(e['origin']).hostname for e in req),request_events=Counter(e['role'] for e in req),
              provider=provider_metadata(live,meter,req),
              returned_model=None,model_version=None,snapshot=None,fingerprint=None,
              n=len(steps),meter=len(tools),flags=flags)
    return dict(task=t,method='recuris',steps=steps),info,dict(task=t,method='recuris',hist=hist)

rows=[collect(*r) for r in files]
sys.stdout.buffer.write(gzip.compress(json.dumps(rows,ensure_ascii=False).encode()))
"""

def main():
    tasks=json.loads((HERE.parent/'tb2/tasks.json').read_bytes())
    valid=[r for r in json.loads(ARCHIVE.read_bytes())['records']
           if r['arm']=='recuris' and r['group'] in ('TB2-50','TB2-39')
           and r['run_state'] in ('done','graded') and r['score'] in (0,1)]
    assert len(valid)==86 and len(tasks)==29
    files=[]
    for r in valid:
        t=r['task']
        if t in tasks:
            p,=r['log_files']
            files.append((t,p,r['sha256'][p],r['score'],r['group'],hashlib.sha256(tasks[t].encode()).hexdigest()))
    assert len(files)==len(set(x[0] for x in files))==28
    ssh=['ssh','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12','-J','jumpServer',
         'research-host-2','python3 -B -']
    raw=subprocess.run(ssh,input=('files='+repr(files)+'\n'+REMOTE).encode(),stdout=subprocess.PIPE,check=True,timeout=180)
    rows=json.loads(gzip.decompress(raw.stdout))
    assert [r[1]['events_sha'] for r in rows]==[f[2] for f in files]
    traces,manifest,turns=zip(*rows)
    products={'turns.json':json.dumps(turns,separators=(',',':'))+'\n',
              'traces.jsonl':''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in traces),
              'manifest.json':json.dumps(manifest,ensure_ascii=False)+'\n'}
    for name,text in products.items():
        path=HERE/name
        if not path.exists() or path.read_text(encoding='utf8')!=text:
            path.write_text(text,encoding='utf8')
    print(len(rows),'trials',sum(r['n'] for r in manifest),'actions')

if __name__=='__main__':
    main()
