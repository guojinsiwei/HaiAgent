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
        write(d/'campaign.json',dict(source=V,baseline=N,model='gpt-6.2-sol',workers=8,max_jobs=25,api_slots=4,
              effort='low',original=str(old),worker=worker,policy=dict(version=2,stallThreshold=3)))
        d.rename(dest)
def rows():
    pool={}
    for root in [F/'core',F/'extension']:
        for f in sorted(root.glob('runs/*/assignment.json')):
            c=read(f);row=c['row'];b=row['benchmark'];d=f.parent
            if c['label']!='native' or not (d/'outcome.json').exists():continue
            z=read(d/'outcome.json')
            recovered=H/'supplement'/d.name/'report.json'
            if z['status']!='scored' and not recovered.is_file():continue
            a=d/'parent/audit';pin=read(a/'pair-identity.json')
            assert c['job']==d.name==z['job'] and pin['source']==N and pin['task']==z['task']==row['id']
            assert pin['experiment']==z['experiment']==c['experiment'] and c['policy']=={'workflow':None}
            assert row in read(root/'plans'/(b+'.json'))['cfg']['plan']['validation']
            if recovered.exists():
                rec=read(recovered)
                assert rec['source']==str(d) and rec['task']==row['task'] and b=='longcli' and rec['environment']==digest(row)
                info=dict(score=rec['score'],tokens=rec['known_tokens'],environment=rec['environment'],regraded=True,
                    requests=rec['calls'],settled=rec['settled'],regrade_sha=sha(recovered))
            else:
                off=read(a/'official.json');t=read(a/'pair-transport.json')
                assert off['id']==pin['task'] and off['score']==z['score'] in (0,1) and t['ok'] and not t.get('unsettled')
                assert t['tokens']==read(d/'parent/result.json')['tokens'] and t['versions']
                assert all(v['requested']==v['returned']=='gpt-6.1-terra' for v in t['versions'])
                info=dict(score=z['score'],tokens=t['tokens'],environment=z['environment'],regraded=False,versions=t['versions'])
            if subprocess.run(['docker','image','inspect',row['image_id']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:continue
            pool.setdefault(b,[]).append(dict(row=row,old=str(d),identity=sha(a/'pair-identity.json'),baseline_model='gpt-6.1-terra',**info))
    order=['appworld','tb21','sweverified','longcli','swepro']
    groups=[]
    for b in order:
        p=pool[b]
        # Maximise group diversity. Score is not used for ranking or ordering.
        ranked=sorted(p,key=lambda a:digest([H.name,a['row']['id']]))
        chosen=[];seen=set()
        for r in ranked:
            if r['row']['group'] not in seen:
                chosen.append(r);seen.add(r['row']['group'])
        chosen=(chosen+[r for r in ranked if r not in chosen])[:5]
        assert len(chosen)==len({a['row']['id'] for a in chosen})==5,(b,len(p))
        groups.append(chosen)
        print(b,'eligible',len(p),'selected',[(a['row']['task'][:26],a['score'],a['regraded']) for a in chosen])
    return [g[i] for i in range(5) for g in groups]
if __name__=='__main__':
    os.umask(0o077)
    stage('five')
    picks=rows()
    f=H/'five/delta.json'
    if not f.exists():write(f,picks)
    assert read(f)==picks
