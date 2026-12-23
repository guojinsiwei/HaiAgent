from pathlib import Path as P
import json,os,hashlib,shutil,subprocess,tempfile
H=P(__file__).resolve().parent
B=H.parent
F=B/'delta-five-20261217'
G=B/'delta-evo-r11-16-20261217'
C=B/'delta-v3-12-20261218'
T=B/'tb2-delta-v3-12-20261218'
N='5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
V='c063151d04f7f77cf3540e77150a84f83165bec712f0cb02099ae9364bc23ccf'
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
        for f in (C/'v2/src').glob('*.mjs'):copy(f,d/'v2'/f.name)
        hashes=[(p.name,sha(p)) for p in sorted((d/'v2').glob('*.mjs'))]
        assert digest(hashes)==V and len(hashes)==50
        p=d/'adapter.py'
        edit(p,"source = ROOT/('native' if job['source']=='"+N+"' else 'frozen_delta')","source = ROOT/'v2'")
        edit(p,"digest(sums if frozen else list(sums.items())) != job['source']","not (digest(list(sums.items())) == job['source'] == '"+V+"')")
        p=d/'pair-loader.mjs'
        s=p.read_text()
        a=s.index('  const source=digest(');b=s.index("  if(!['parent'",a)
        p.write_text(s[:a]+"  const source=digest(src);\n  const expected='"+V+"';\n"+s[b:])
        edit(p,'src.length!==(native?44:45)','src.length!==50')
        edit(p,'monitorEnabled:frozen','monitorEnabled:false')
        edit(p,'trainingPolicy:policy,','')
        edit(p,'const w=policy.workflow;','const w=policy.workflow;\n  if(w!==null)return false;')
        edit(p,"const root=new URL", """import {parseReviewPolicy} from '../src/review-timing.mjs';
export const deltaReviewPolicy=realpathSync(new URL('./v2-review.json',import.meta.url));
const checkedReview=parseReviewPolicy(JSON.parse(readFileSync(deltaReviewPolicy,'utf8')));
if(checkedReview.version!==2||checkedReview.stallThreshold!==3)throw Error('fixed review mismatch');
const root=new URL""")
        edit(p,"const config={...profile,workspace,","const config={...profile,deltaReviewPolicy,workspace,")
        edit(d/'adapter.py',"    host.mkdir()","""    host.mkdir()
    (host/'v2-review.json').write_text(json.dumps(dict(version=2,stallThreshold=3)))""")
        p=d/'pair-check.mjs'
        edit(p,'const delta=true;', 'const delta=false;')
        edit(p,'if(!delta)trace(rows,pin);',"""const timing=rows.filter(r=>r.event==='delta_review_policy_loaded');
if(!timing.length || !timing.every(r=>r.sourceHash===source && r.taskId===task && r.validationId===experiment &&
 r.policy?.version===2 && r.policy.stallThreshold===3) || data.roles.monitor) throw Error('v2 policy or disabled Monitor mismatch');""")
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
        for f in (old/'native').glob('*.mjs'):copy(f,d/'native'/f.name)
        native={f.name:sha(f) for f in sorted((d/'native').glob('*.mjs'))}
        assert len(native)==44 and digest(native)==N
        for suffix in ('loader','check'):
            n=d/('native-'+suffix+'.mjs')
            copy(old/('pair-'+suffix+'.mjs'),n)
            edit(n,'gpt-6.1-terra','gpt-6.2-sol')
        p=d/'adapter.py'
        edit(p,"source = ROOT/'v2'",f"source = ROOT/('native' if job['source']=='{N}' else 'v2')")
        edit(p,"not (digest(list(sums.items())) == job['source'] == '"+V+"')",
             f"job['source'] not in ('{N}','{V}') or digest(sums if job['source']=='{N}' else list(sums.items())) != job['source']")
        for path,suffix in [(p,'loader'),(d/'engine.py','check')]:
            edit(path,f"ROOT/'pair-{suffix}.mjs'",f"ROOT/('native-{suffix}.mjs' if job['source']=='{N}' else 'pair-{suffix}.mjs')")
        for n in ('relay10.py','five.py'):
            assert sha(d/n)==sha(D/n),n
        from stability import install
        install(d,edit,copy)
        d.rename(dest)
O=B/'paired-five25-sol-20261218/five'
D=B/'v3-five25-sol-20261218/five'
S=B/'swev-delta-r43-20261215'


def rows():
    plan=read(C/'v2-plan.json')
    assert plan['sourceHash']==V and plan['policies']['monitor-off']==dict(version=2,stallThreshold=3)
    cases=read(D/'checked.json')['jobs']
    from collections import Counter
    assert Counter(c['row']['benchmark'] for c in cases)==dict.fromkeys(['tb21','sweverified','appworld','longcli','swepro'],5)
    assert len(set(c['row']['id'] for c in cases))==25
    rows=[]
    for c,b in zip(cases,read(D/'delta.json')):
        r=c['row'];d=D/'runs'/c['job']
        assert c==read(d/'assignment.json') and r==b['row']
        rows.append(dict(row=r,v3_job=c['job'],identity=sha(d/'parent/audit/pair-identity.json'),environment=b['environment'],label='v2',source=V))
    assert len(rows)==25
    return rows
if __name__=='__main__':
    os.umask(0o077)
    picks=rows()
    stage('five')
    for n,obj in [('delta',picks),('retained',[])]:
        f=H/'five'/(n+'.json')
        if not f.exists():write(f,obj)
        assert read(f)==obj
    print('fixed v2',V,'monitor off, 25 validation tasks')
