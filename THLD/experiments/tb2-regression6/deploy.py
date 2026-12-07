from pathlib import Path
import json,shutil
R=Path('/mnt/sdb/home/lizh639/thld-tb2-regression6-20261126')
R.mkdir(exist_ok=False)
PREV=Path('/mnt/sdb/home/lizh639/thld-tb2-retry2-20261125')
BASE=Path('/mnt/sdb/home/lizh639/tb2-hld-recuris50-20261020')
tasks=['log-summary-date-ranges','sqlite-db-truncate','write-compressor','build-cython-ext','git-leak-recovery','schemelike-metacircular-eval']
for n in ['agents.py','runtime.tar.gz','entry.mjs']:shutil.copy2(PREV/n,R/n)
s=(PREV/'entry_harbor.py').read_text().replace('tb2-hld-v9-failed8-20261022','tb2-hld-recuris50-20261020')
i=s.index('original=Trial._compute_agent_timeout_sec');j=s.index('from harbor.cli.main import app')
s=s[:i]+'''import json
original_phase=Trial._run_agent_phase
async def timed_phase(self,*args,**kwargs):
    kwargs['timeout_sec']=7500.0
    (self.paths.trial_dir/'effective-agent-timeout.json').write_text(json.dumps(dict(timeout_sec=7500,inner_timeout_sec=7200)))
    return await original_phase(self,*args,**kwargs)
Trial._run_agent_phase=timed_phase
'''+s[j:]
(R/'entry_harbor.py').write_text(s)
rows=[]
for t in tasks:
    p=next((BASE/'jobs').glob('*hld*'+t+'/*/result.json'));d=json.loads(p.read_text())
    assert d['verifier_result']['rewards']['reward']==1 and not d.get('exception_info')
    rows.append(dict(task=t,trial=str(p.parent),reward=1,usage=json.loads((p.parent/'agent/live/shared-state.json').read_text())))
(R/'historical.json').write_text(json.dumps(rows,indent=2))
s=(PREV/'campaign.py').read_text();s=s[:s.index("if __name__=='__main__':")].replace('tb2-hld-v9-failed8-20261022','tb2-hld-recuris50-20261020')
s=s.replace("PY=OLD/'venv/bin/python'","PY=Path('/mnt/sdb/home/lizh639/tb2-hld-v9-failed8-20261022/venv/bin/python')")
s=s.replace("TASKS=['chess-best-move','gcode-to-text','polyglot-c-py']",'TASKS='+repr(tasks))
s+='''
def evaluate(task):
    import hashlib,tomllib
    sys.path.append(str(OLD))
    from image_readiness import ensure
    try:ensure(task)
    except RuntimeError as e:
        if 'identity' not in str(e).lower():raise
    image=tomllib.loads((OLD/'dependencies/official/tasks'/task/'task.toml').read_text())['environment']['docker_image']
    doc=json.loads(subprocess.check_output(['docker','image','inspect',image]))[0]
    cfg=doc['Config'];content=dict(rootfs=doc['RootFS'],arch=doc['Architecture'],os=doc['Os'],config={k:cfg.get(k) for k in ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')})
    fingerprint=hashlib.sha256(json.dumps(content,sort_keys=True).encode()).hexdigest()
    p=next((OLD/'jobs').glob('*hld*'+task+'/*/agent/image-check.json'))
    assert json.loads(p.read_text())['signature']['images']['main']==[fingerprint]
    pre=run(task,True)
    proof=json.loads((Path(pre['trial'])/'effective-agent-timeout.json').read_text());assert proof['timeout_sec']==7500
    return run(task,False)
if __name__=='__main__':
    from concurrent.futures import ThreadPoolExecutor,as_completed
    os.environ['THLD_MODEL_KEY']=json.load(sys.stdin)['key']
    (R/'started.json').open('x').write(json.dumps(dict(time=time.time(),concurrency=2,paid_retries=0)))
    results=[]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures={pool.submit(evaluate,t):t for t in TASKS}
        for f in as_completed(futures):
            try:results.append(f.result())
            except Exception as e:results.append(dict(task=futures[f],engineering_failure=str(e)))
            (R/'results.json').write_text(json.dumps(results,indent=2))
    (R/'finished.json').write_text(json.dumps(dict(time=time.time(),results=results),indent=2))
'''
(R/'campaign.py').write_text(s)
assert (BASE/'image_readiness.py').exists()
(R/'ready.json').write_text(json.dumps(dict(tasks=tasks,concurrency=2,max_tokens=20000000,auxiliary_output=16384,max_requests=400,inner_seconds=7200,outer_seconds=7500,paid_attempts_each=1,preflight_required=True),indent=2))
print('prepared',str(R))
