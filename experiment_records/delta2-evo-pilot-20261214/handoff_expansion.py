"""One-time handoff after preparation of the final two training images."""
from run_expansion import *
from delta2_evo.deployment import reviewer
import subprocess
APPROVED={'swegym:facebookresearch__hydra-2543':('prereq-exqvco_3','-p no:snail -p no:pytest_snail'),
          'swegym:python__mypy-10683':('prereq-26a26axt','--maxprocesses=2')}
proof={}
original_command=reviewer.command

def check_command(spec,name,cwd,cmd):
    args=original_command(spec,name,cwd,cmd)
    setting=spec['environment'].get('PYTEST_ADDOPTS')
    if setting:
        idx=next(i for i,x in enumerate(args) if x.startswith('PYTEST_ADDOPTS='))
        args[idx]+=' '+setting
    return args

def solve(**kw):
    name=kw['job']['task']
    spec=kw['spec']
    if name in APPROVED:
        folder, opts=APPROVED[name]
        assert spec['image']==proof[name]['image'] and spec['workspace']=='/testbed'
        if 'hydra-' in name:
            cmd=['docker','run','--rm',*spec['dockerArgs'],spec['image'],'bash','-ec',
              'export PATH=/opt/miniconda3/envs/testbed/bin:$PATH; python setup.py antlr && python -B -c "import hydra" && git diff --exit-code --quiet']
            with (kw['directory']/'parser-build.log').open('xb') as f:
                subprocess.run(cmd,stdin=subprocess.DEVNULL,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=150)
        spec['environment']['PYTEST_ADDOPTS']=opts
        (kw['directory']/'environment-preparation.json').write_text(json.dumps(dict(preflight=folder,pytest=opts,antlr='hydra-' in name,grader_changed=False)))
    return launch.solve(**kw)

def takeover():
    jobs=c.read(s/'pending.json')
    names=[j['task'] for j in jobs]
    assert c.read(s/'expansion.json')['tasks']==names and len(set(names))==13
    assert all(j['experiment']==experiment and j['arm']=='parent' and j['policyId']==policy for j in jobs)
    for j in jobs:
        name=j['task']
        if name in APPROVED:
            folder,opts=APPROVED[name]
            row=c.read(root/folder/'verified.json')
            img='sweb.eval.x86_64.'+name.split(':')[1].lower()+':latest'
            assert row['name']==name and row['image']==c.image(img) and opts in row['command']
            assert [x['code'] for x in row['results']]==[1,1,0] and '1 passed' in row['results'][2]['out']
            proof[name]=row
        else:assert (root/'checks'/(j['id']+'.pass')).read_text()==name
    assert len(proof)==2
    launch.install_prebuilt()
    c.install_prep()
    reviewer.command=check_command
    print('route',gate.verify(),flush=True)
    # The primary process owns the eleven standard checks. The two with
    # separate build requirements have no primary admission marker.
    remaining=[j for j in jobs if j['task'] in APPROVED]
    for j in remaining:
        assert not (root/'checks'/(j['id']+'.pass')).exists()
        assert not (s/'attempts'/j['id']).exists()
    assert len(remaining)==2
    marker=root/'HOLD'
    def primary_pending():
        return [j for j in jobs if j['task'] not in APPROVED and not (s/'attempts'/j['id']).exists()]
    while primary_pending():
        if marker.exists():return
        if c.read(root/'dispatch.json')['state']!='running':raise RuntimeError('check primary scheduler')
        print('awaiting primary dispatch', [j['task'] for j in primary_pending()],flush=True)
        time.sleep(8)
    # Wait for the primary's next heartbeat, covering the short interval
    # between creating an attempts folder and acquiring the in-flight claim.
    while True:
        state=c.read(root/'dispatch.json')
        if marker.exists():return
        if set(state['waiting'])<=set(APPROVED):break
        time.sleep(4)
    print('primary cohort dispatched',flush=True)
    active={}
    with ThreadPoolExecutor(4) as pool:
        while True:
            for f in list(active):
                if f.done():
                    name=active.pop(f)
                    try:f.result()
                    except Exception:traceback.print_exc()
            busy={f.parent.name for f in (s/'attempts').glob('*/in-flight')}|{j['id'] for j in active.values()}
            for j in list(remaining):
                if len(busy)>=4 or marker.exists():break
                assert not (root/'checks'/(j['id']+'.pass')).exists()
                assert not (s/'attempts'/j['id']).exists() and not (s/'results'/j['id']).exists()
                gate.verify()
                if marker.exists():break
                remaining.remove(j)
                active[pool.submit(run_job,s,j['id'],solve,**launch.META)]=j
                busy.add(j['id'])
                print('started',j['task'],flush=True)
            graded,failed,live={},{},[]
            for j in jobs:
                name=j['task']
                d=s/'attempts'/j['id']
                result=s/'results'/j['id']
                if (result/'run.json').exists():graded[name]=c.read(result/'official.json')['score']
                elif j['id'] in busy:live.append(name)
                elif j not in remaining:
                    stop=next(d.glob('*/audit/provider-stop.json'),None)
                    failed[name]=c.read(stop)['reason'] if stop else 'inspect attempt'
            done=not busy and (not remaining or marker.exists())
            phase=('manual_hold' if marker.exists() else 'review_required' if failed else 'finished') if done else 'running'
            snapshot=dict(time=time.time(),pid=os.getpid(),state=phase,live=live,waiting=[j['task'] for j in remaining],graded=graded,failed=failed)
            tmp=root/'cohort-live.tmp'
            tmp.write_text(json.dumps(snapshot))
            tmp.replace(root/'cohort-live.json')
            print(json.dumps(snapshot),flush=True)
            if done:break
            if active:wait(active,timeout=8,return_when=FIRST_COMPLETED)
            else:time.sleep(6)

if __name__=='__main__':
    os.umask(0o077)
    os.environ['PATH']=str(root)+':'+os.environ['PATH']
    with open('handoff.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        takeover()
