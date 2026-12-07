"""Build independent benchmark drivers without changing the active baseline.

Executed on the server only. No model calls. Model keys remain runtime-only links.
All attempts reuse the already authorized cumulative task/total accounting DB.
"""
import hashlib,json,shutil,time
from pathlib import Path

R=Path(__file__).resolve().parent
C=R.parent
B=C.parent/'opencua-baseline-516-20261026'
ARMS=['vlaa_gui','asm','agent_s1_fixed']
def read(p):return json.loads(p.read_text())
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def link(src,dst):
    dst.parent.mkdir(parents=True,exist_ok=True)
    if not dst.exists():dst.symlink_to(src.resolve(),target_is_directory=src.is_dir())
def replace(p,old,new):
    s=p.read_text();assert old in s,(p,old);p.write_text(s.replace(old,new))

def main():
    assert (C/'QUEUE-HOLD.json').exists()
    assert not (R/'environments').exists(),'Do not overwrite a deployed revision'
    # The exact baseline executor/parser/coordinate adapter must match.
    for name in ['python/suz_agent.py','python/compat.py','vendor/opencua/opencua_agent.py',
                 'vendor/opencua/prompts.py','vendor/opencua/utils.py']:
        assert sha(R/'opencua_base'/name)==sha(B/'osworld-repair1/SUZ'/name),name
    lock=read(C/'selection.lock.json')
    for bench,item in lock['benchmarks'].items():
        assert sha(C/'cohorts'/bench/'manifest.json')==item['manifest_sha256']
        for row in read(C/'cohorts'/bench/'manifest.json')['tasks']:
            assert sha(C/'cohorts'/bench/row['path'])==row['sha256']
    bank=C/'fixed-memory/agent_s1';provenance=read(bank/'provenance.json')
    assert provenance['independent_preparation'] and provenance['excluded_evaluation_tasks']
    assert len(provenance['trial_results'])==3 and all(t['passed'] for t in provenance['trial_results'])
    for name,digest in provenance['files'].items():assert sha(bank/name)==digest
    shutil.copytree(bank,R/'fixed-memory')
    provenance.update(ready_for_evaluation=True,coverage_review_pending=False,
        coverage_review='Three synthetic UI practices only: note entry/save, dropdown theme, checkbox preference; small fixed bank explicitly reported',
        execution_migration='Experiences prepared by native Worker; retained unchanged as a fixed independent prior',
        reviewed_at=time.time())
    save(R/'fixed-memory/provenance.json',provenance)
    # Each run gets a fresh private bank. Model cache is CPU-only and shared read-only.
    link(C/'embedding-cache',R/'embedding-cache')
    rows=[]
    for bench in lock['benchmarks']:
        source=B/({'osworld':'osworld-repair1','webarena_verified':'webarena_verified-repair1',
                   'androidworld':'androidworld-repair2'}[bench])
        frozen=read(C/'cohorts'/bench/'manifest.json')['tasks']
        for arm in ARMS:
            dst=R/'environments'/bench/arm;dst.mkdir(parents=True)
            for p in source.glob('*.py'):shutil.copy2(p,dst/p.name)
            if (source/'harness').exists():shutil.copytree(source/'harness',dst/'harness',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
            for name in ['logs','runs','assets']: (dst/name).mkdir(exist_ok=True)
            link(R/'opencua_base',dst/'SUZ')
            link(C/'secrets',dst/'secrets')
            # Android launch mounts ROOT.parent/accounting; all arms share the old DB.
            link(C/'accounting',dst.parent/'accounting')
            taskrows=[]
            for row in frozen:
                p=C/'cohorts'/bench/row['path'];out=dst/row['path'];out.parent.mkdir(exist_ok=True)
                shutil.copy2(p,out);taskrows.append({**row,'path':row['path']})
                if bench=='osworld' and (source/'assets'/row['id']).exists():
                    shutil.copytree(source/'assets'/row['id'],dst/'assets'/row['id'])
            save(dst/'task-manifest.json',dict(tasks=taskrows))
            cfg=read(source/'model-config.json')
            assert cfg['solver_model'].lower()=='glm-5.3-flash' and cfg['coordinate_type']=='absolute'
            assert not any(k.lower() in {'api_key','password','token'} for k in cfg)
            cfg.update(method=arm,benchmark=bench,allow_live=True,max_requests=400,budget_cny=8,max_seconds=7200,
                fixed_memory_path=str(R/'fixed-memory') if bench=='osworld' else '/methods/fixed-memory')
            save(dst/'model-config.json',cfg)
            if bench=='osworld':
                for name in ['OSWorld','vm','.venv']:link(source/name,dst/name)
                replace(dst/'environment.py',"'experiment':'opencua-baseline-516-20261026'","'experiment':'gui-methods-opencua-r1'")
                (dst/'common.py').write_text('''import hashlib,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
RELEASE=ROOT.parents[2]
CAMPAIGN=RELEASE.parent
SOURCE=ROOT/'SUZ'
sys.path.insert(0,str(RELEASE))
def deployment_hash():
    return hashlib.sha256((RELEASE/'release-lock.json').read_bytes()).hexdigest()
def verify_ready():
    from release_gate import verify
    return verify()
def config(task,mode,bucket=None):
    base=json.loads((ROOT/'model-config.json').read_text())
    return {**base,'task_id':task,'mode':mode,'shared_budget':{'path':str(CAMPAIGN/'accounting/budget.sqlite'),
      'bucket':'osworld/'+base['method']+'/'+task,'total_limit_cny':5760,'bucket_limit_cny':8}}
''')
                replace(dst/'worker.py','from python.suz_agent import SUZAgent','from method_proxy import MethodProxy as SUZAgent')
                replace(dst/'worker.py',"choices=['opencua_baseline','suz']",'choices='+repr(ARMS))
            else:
                # Unified CPU dependencies in a release-specific Docker image.
                for name in ['runtime_preflight.py']:
                    (dst/'harness'/name).write_text('from method_proxy import verify_runtime\n')
                shutil.copy2(R/'method_proxy.py',dst/'harness/method_proxy.py')
                worker=dst/'harness'/('web_worker.py' if bench=='webarena_verified' else 'worker.py')
                replace(worker,'from python.suz_agent import SUZAgent','from method_proxy import MethodProxy as SUZAgent')
                replace(worker,'total_limit_cny=4128','total_limit_cny=5760') if bench=='webarena_verified' else replace(worker,"'total_limit_cny':4128","'total_limit_cny':5760")
                if bench=='webarena_verified':
                    replace(worker,"bucket='webarena_verified/opencua_baseline/'+str(spec['task_id'])","bucket='webarena_verified/'+cfg['method']+'/'+str(spec['task_id'])")
                    replace(worker,"mode='opencua_baseline'",'mode='+repr(arm))
                    link(source/'sites',dst/'sites')
                    shutil.copy2(source/'grader-ready.json',dst/'grader-ready.json')
                    target=dst/'launch.py';shutil.copy2(B/'queue_web_repair1.py',target)
                    replace(target,"ROOT=Path(__file__).resolve().parent/'webarena_verified-repair1';CAMPAIGN=ROOT.parent",
                        'ROOT=Path(__file__).resolve().parent;CAMPAIGN=Path('+repr(str(C))+')')
                    replace(target,"sys.path.insert(0,str(CAMPAIGN));",'sys.path.insert(0,'+repr(str(B))+');')
                    replace(target,"'runs/opencua_baseline'",repr('runs/'+arm))
                else:
                    replace(worker,"choices=['opencua_baseline','suz']",'choices='+repr(ARMS))
                    target=dst/'launch.py'
                    # Source-only fingerprint for release-specific tasks; gate written after offline validation.
                replace(target,"'experiment':'opencua-baseline-516-20261026'","'experiment':'gui-methods-opencua-r1'")
                replace(target,"SECRET=Path('/data/share/lizh639/suz-osworld30-20261024/secrets/api-key')",
                    'SECRET=Path('+repr(str(C/'secrets/api-key'))+')')
                replace(target,"volumes=volumes,", "volumes={**volumes, "+repr(str(R/'opencua_base'))+":{'bind':'/campaign/SUZ','mode':'ro'}},")
            rows.append(dict(benchmark=bench,arm=arm,path=str(dst)))
    shutil.copy2(B/'webarena-verified-full.json',C/'webarena-verified-full.json')
    save(R/'environment-deployment.json',dict(created=time.time(),roots=rows,paid_calls=0,budget_path=str(C/'accounting/budget.sqlite')))
    print(json.dumps(dict(roots=len(rows),tasks_per_arm=240,paid_calls=0)))

if __name__=='__main__':main()
