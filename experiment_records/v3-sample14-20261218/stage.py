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
    old=G if lane=='gym' else F/'extension'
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
        write(d/'campaign.json',dict(source=V,baseline=N,model=read(old/'campaign.json')['model'],workers=2 if lane=='gym' else 4,
                max_jobs=2 if lane=='gym' else 10,effort='low',original=str(old),policy=dict(version=2,stallThreshold=3)))
        d.rename(dest)
def rows(lane):
    gym=lane=='gym'
    roots=[G] if gym else [F/'core',F/'extension']
    model=read((H/lane)/'campaign.json')['model']
    pool={}
    for root in roots:
        for f in sorted(root.glob('runs/*/assignment.json')):
            c=read(f);row=c['row'];b=row['benchmark'];d=f.parent
            if c['label']!='native' or (gym and b!='swegym') or row['task'] in read(T/'timing-plan.json')['tasks']:continue
            if not (d/'outcome.json').exists():continue
            z=read(d/'outcome.json')
            if z['status']!='scored':continue
            a=d/'parent/audit';t=read(a/'pair-transport.json');pin=read(a/'pair-identity.json');off=read(a/'official.json')
            assert c['job']==d.name==z['job'] and pin['source']==N and pin['task']==off['id']==z['task']==row['id']
            assert pin['experiment']==z['experiment']==c['experiment'] and c['policy']=={'workflow':None}
            assert off['score']==z['score'] in (0,1) and t['ok'] and not t.get('unsettled') and t['tokens']==read(d/'parent/result.json')['tokens']
            assert t['versions'] and all(v['requested']==v['returned']==model for v in t['versions'])
            if not gym:assert row in read(root/'plans'/(b+'.json'))['cfg']['plan']['validation']
            if subprocess.run(['docker','image','inspect',row['image_id']],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL).returncode:continue
            pool.setdefault(b,[]).append(dict(row=row,old=str(d),score=z['score'],tokens=t['tokens'],environment=z['environment'],
                    identity=sha(a/'pair-identity.json'),versions=t['versions']))
    order=['swegym'] if gym else ['sweverified','tb21','longcli','appworld','swepro']
    pairs=[]
    for b in order:
        p=pool[b]
        opts=[(a,c) for a in p if a['score']==1 for c in p if c['score']==0]
        assert opts,(b,len(p))
        a,c=min(opts,key=lambda pair:(pair[0]['row']['group']==pair[1]['row']['group'],digest([H.name,*[r['row']['id'] for r in pair]])))
        pairs.append((a,c))
    picks=[pair[(i+j)%2] for i in (0,1) for j,pair in enumerate(pairs)]
    assert len({r['row']['id'] for r in picks})==len(picks)
    for p in picks:print(lane,p['row']['id'][:54],p['score'],p['tokens'])
    return picks
if __name__=='__main__':
    os.umask(0o077)
    for lane in ('five','gym'):
        stage(lane)
        picks=rows(lane)
        f=H/lane/'delta.json'
        if not f.exists():write(f,picks)
        assert read(f)==picks
