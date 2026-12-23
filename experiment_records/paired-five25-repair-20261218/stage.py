from pathlib import Path as P
import json,os,hashlib,shutil,subprocess,tempfile
H=P(__file__).resolve().parent
B=H.parent
F=B/'delta-five-20261217'
G=B/'delta-evo-r11-16-20261217'
C=B/'delta-v3-12-20261218'
T=B/'tb2-delta-v3-12-20261218'
N='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
V='e47c9e823b5e6d4de3705f3f0444dc79d0994870aa346579ba14bf038562145a'
def read(p):return json.loads(p.read_bytes())
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def digest(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def write(p,v):
    with p.open('x') as f:json.dump(v,f,indent=2)
def copy(src,dst):
    assert src.resolve()==src and src.is_file()
    dst.parent.mkdir(exist_ok=True,parents=True)
    shutil.copyfile(src,dst)
def edit(p,a,b):
    s=p.read_text()
    assert s.count(a)==1,(p,a)
    p.write_text(s.replace(a,b))
def stage(lane):
    assert lane=='five'
    old=F/'extension'
    dest=H/lane
    if dest.exists():return
    with tempfile.TemporaryDirectory(dir=H) as name:
        d=P(name)
        for pat in ['*.py','*.mjs','delta2_evo/**/*','finish/*.py','finish/*.mjs','ops/*.py','ops/*.mjs','plans/*.json',
                    'app_ready.json','gym_ready.json','gym_manifest.json','all.json','gym_plan.json','binding.json','evolved11.json','pilot-exclusions.json']:
            for f in old.glob(pat):
                if f.is_file() and f.suffix in ('.mjs','.py','.json','.yml','.yaml','.sh','.js','.txt','.toml'):
                    copy(f,d/f.relative_to(old))
        for n in ['venv','assets','projects']:
            tgt=(old/n).resolve(strict=True)
            assert tgt==B/'delta2-evo-pilot-20261214'/n
            (d/n).symlink_to(tgt)
        for k in ('logs','runs'):(d/k).mkdir()
        for f in (C/'project/src').glob('*.mjs'):copy(f,d/'v3'/f.name)
        hashes=[(p.name,sha(p)) for p in sorted((d/'v3').glob('*.mjs'))]
        assert digest(hashes)==V and len(hashes)==51
        p=d/'adapter.py'
        edit(p,"source = ROOT/('native' if job['source']=='"+N+"' else 'frozen_delta')","source = ROOT/'v3'")
        edit(p,"digest(sums if frozen else list(sums.items())) != job['source']","not (digest(list(sums.items())) == job['source'] == '"+V+"')")
        p=d/'pair-loader.mjs'
        s=p.read_text()
        a=s.index('  const source=digest(');b=s.index("  if(!['parent'",a)
        p.write_text(s[:a]+"  const source=digest(src);\n  const expected='"+V+"';\n"+s[b:])
        edit(p,'src.length!==(native?44:45)','src.length!==51')
        edit(p,'monitorEnabled:frozen','monitorEnabled:false')
        edit(p,'trainingPolicy:policy,','')
        edit(p,'const w=policy.workflow;','const w=policy.workflow;\n  if(w!==null)return false;')
        p=d/'pair-check.mjs'
        edit(p,'const delta=true;', 'const delta=false;')
        edit(p,'if(!delta)trace(rows,pin);',"""const timing=rows.filter(r=>r.event==='delta_review_policy_loaded');
if(!timing.length || !timing.every(r=>r.sourceHash===source && r.taskId===task && r.validationId===experiment &&
 r.policy?.version===2 && r.policy.stallThreshold===3) || data.roles.advisor || data.roles.diagnostic_advisor ||
 data.roles.supervisor) throw Error('v3 policy or disabled role mismatch');""")
        for file in ('delta2_evo/infra/stream.mjs','delta2_evo/profiles/tb2-gpt.json','delta2_evo/deployment/route.yml',
                     'pair-check.mjs','pair-loader.mjs','relay10.py','five.py'):
            edit(d/file,'gpt-6.1-terra','gpt-6.2-sol')
        edit(d/'adapter.py',"""(infra/'pair-stream.mjs').write_bytes(stream.replace('gpt-6.2-sol','gpt-6.1-terra').encode())""","""(infra/'pair-stream.mjs').write_bytes(stream.encode())""")
        files=['host/solver.mjs','infra/responses.mjs','infra/stream.mjs','profiles/tb2-gpt.json','profiles/v2.json','package.json']
        worker=digest([sha(d/'delta2_evo'/f) for f in files])
        assert worker=='4dc09f1a6eda529353b5040dc6f4d1c88050ee1c6fabab85d53fb787711bf647'
        edit(d/'adapter.py',read(old/'binding.json')['worker'],worker)
        write(d/'campaign.json',dict(source=V,baseline=N,model='gpt-6.2-sol',workers=8,max_jobs=24,api_slots=4,
              effort='low',original=str(old),worker=worker,policy=dict(version=2,stallThreshold=3)))
        for f in (old/'native').glob('*.mjs'):copy(f,d/'native'/f.name)
        native={f.name:sha(f) for f in sorted((d/'native').glob('*.mjs'))}
        assert len(native)==44 and digest(native)==N
        for suffix in ('loader','check'):
            n=d/('native-'+suffix+'.mjs')
            copy(old/('pair-'+suffix+'.mjs'),n)
            edit(n,'gpt-6.1-terra','gpt-6.2-sol')
        p=d/'adapter.py'
        edit(p,"source = ROOT/'v3'",f"source = ROOT/('native' if job['source']=='{N}' else 'v3')")
        edit(p,"not (digest(list(sums.items())) == job['source'] == '"+V+"')",
             f"job['source'] not in ('{N}','{V}') or digest(sums if job['source']=='{N}' else list(sums.items())) != job['source']")
        for path,suffix in [(p,'loader'),(d/'engine.py','check')]:
            edit(path,f"ROOT/'pair-{suffix}.mjs'",f"ROOT/('native-{suffix}.mjs' if job['source']=='{N}' else 'pair-{suffix}.mjs')")
        for n in ('pair-loader.mjs','pair-check.mjs','relay10.py','five.py'):
            assert sha(d/n)==sha(D/n),n
        from stability import install
        install(d,edit,copy)
        d.rename(dest)
O=B/'paired-five25-sol-20261218/five'
D=B/'v3-five25-sol-20261218/five'
S=B/'swev-delta-r43-20261215'


def matched(a,arm,r):
    t=read(a/'pair-transport.json');i=read(a/'pair-identity.json');o=read(a/'official.json')
    assert t['experiment']==i['experiment'] and i['source']=={'v3':V,'delta':N}[arm]
    assert t['task']==i['task']==r['id'] and o['id'] in (r['id'],r['task']) and o['score'] in (0,1)
    assert t['ok'] and not t['unsettled'] and t['versions'] and t['tokens']>0
    assert all(x['requested']==x['returned']=='gpt-6.2-sol' and x['endpoint']=='https://api-cn.relaycore.cn/v1/responses' for x in t['versions'])
    if arm=='delta':
        assert i['arm']=='delta' and o['image']==r['image_id']==read(S/'baseline'/r['task']/'ok.json')['image']
    return dict(task=r['id'],label=arm,score=o['score'],tokens=t['tokens'],audit=str(a),versions=t['versions'])
def rows():
    prior=read(D/'complete.json')
    assert len(prior['done'])==25 and not prior['active'] and not prior['waiting']
    saved=[];fix=[];new=[]
    from collections import Counter
    cases=read(D/'checked.json')['jobs']
    assert Counter(c['row']['benchmark'] for c in cases)==dict.fromkeys(['tb21','sweverified','appworld','longcli','swepro'],5)
    for c,b in zip(cases,read(D/'delta.json')):
        r=c['row'];d=D/'runs'/c['job'];a=d/'parent/audit'
        assert c==read(d/'assignment.json') and c['behavior']==V and r==b['row']
        assert read(a/'pair-identity.json')['source']==V
        z=read(d/'outcome.json')
        rec=dict(row=r,v3_job=c['job'],identity=sha(a/'pair-identity.json'),environment=b['environment'])
        if z['status']=='scored':
            m=matched(a,'v3',r)
            assert z['score']==m['score'] and z['environment']==b['environment']
            saved.append(m)
        else:
            assert not (a/'official.json').exists() and any(x in str(z['reason']) for x in ('gpt_invalid_sse_json','gpt_stream_missing_final_receipt'))
            assert any(json.loads(l).get('event')=='reconciliation_required' for l in (a/'host-ledger.jsonl').read_bytes().splitlines())
            fix.append(dict(rec,label='v3',source=V))
        if r['benchmark']=='sweverified':saved.append(matched(S/'runs'/r['task']/'delta/audit','delta',r))
        else:new.append(dict(rec,label='delta',source=N))
    assert (len(fix),len(new),len(saved))==(4,20,26)
    assert Counter((m['task'],m['label']) for m in saved)+Counter((m['row']['id'],m['label']) for m in fix+new)==Counter((c['row']['id'],arm) for c in cases for arm in ['v3','delta'])
    assert len(set(c['row']['id'] for c in cases))==25
    return fix+new,saved
if __name__=='__main__':
    os.umask(0o077)
    picks,saved=rows()
    stage('five')
    for n,obj in [('delta',picks),('retained',saved)]:
        f=H/'five'/(n+'.json')
        if not f.exists():write(f,obj)
        assert read(f)==obj
    print('verified 26 retained, 4 interrupted, 20 new')
