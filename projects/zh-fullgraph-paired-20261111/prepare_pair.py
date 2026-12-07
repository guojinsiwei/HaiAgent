from pathlib import Path
import json,shutil,sys,os,hashlib,time,subprocess
R=Path(__file__).resolve().parent
OLD=R.parent/'zh-a-batch-restart-20261111'
os.environ['PATH']='/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz/.venv/bin:'+os.environ['PATH']
sys.path.insert(0,str(R/'source'))
from additive.graph import initial_graph,solver_seed_graph
from additive.config import validate_config
from additive.evolution import Registry
def save(p,v):p.parent.mkdir(parents=True,exist_ok=True);p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
assert not (R/'A').exists() and not (R/'B').exists(),'Fresh pair only; do not reset a started Registry'
shutil.copytree(OLD/'os_environment',R/'os_environment',symlinks=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc','assets'))
configs={};initial={}
for arm,graph in [('A',solver_seed_graph()),('B',initial_graph())]:
    armroot=R/arm;armroot.mkdir()
    for name in ('source','os_environment','native_base.py','batch.py'):
        (armroot/name).symlink_to(R/name,target_is_directory=(R/name).is_dir())
    (armroot/'source-lock.json').symlink_to(R/'source-lock.json')
    for bench in ('osworld_verified','webarena_verified'):
        r=armroot/bench;r.mkdir()
        for name in ('source','os_environment'):(r/name).symlink_to(R/name,target_is_directory=True)
        for name in ('tasks.json','plan.json'):shutil.copyfile(OLD/bench/name,r/name)
        cfg=json.loads((OLD/bench/'configs/without_memory.json').read_text())
        cfg.update(graph=graph,design='fullgraph_paired_v1')
        cfg=validate_config(cfg);save(r/'configs/without_memory.json',cfg)
        registry=Registry(r/'arms/without_memory/train/registry',cfg)
        save(r/'initial-version.json',registry.current());configs[arm,bench]=cfg;initial[arm,bench]=registry.current()
for bench in ('osworld_verified','webarena_verified'):
    a,b=(dict(configs[x,bench]) for x in ('A','B'));a.pop('graph');b.pop('graph');assert a==b
    assert (R/'A'/bench/'tasks.json').read_bytes()==(R/'B'/bench/'tasks.json').read_bytes()
files=[p for p in (R/'source').rglob('*') if p.is_file() and p.suffix in ('.py','.mjs','.json') and not any(x in ('__pycache__','.test-tmp') for x in p.parts)]
files += [R/'batch.py',R/'native_base.py']
save(R/'source-lock.json',{'files':{p.relative_to(R).as_posix():hashlib.sha256(p.read_bytes()).hexdigest() for p in files},'at':time.time()})
save(R/'EXPERIMENT-IDENTITY.json',dict(at=time.time(),groups=['ZH_A','ZH_B'],shared_executor=str(R/'source'),
    only_algorithm_difference='initial graph',A='single Solver model role',B='full original YZ workflow with explicit Critic contract review, completion review, evidence retrieval and recovery',
    initial_versions={arm:{bench:initial[arm,bench]['version_id'] for bench in ('osworld_verified','webarena_verified')} for arm in ('A','B')},
    retained=dict(task_order=True,task_splits=True,glm53flash_low=True,global_shared_pool=True,learning_every=4,publication='local_executable_trial',quality_gain_proven=False,cumulative_ledgers=True,cross_task_task_memory=False),
    superseded_runs=[str(OLD),str(R.parent/'zh-no-memory-batch-20261110')],old_results_preserved=True,voluntary_abandonment=False))
print('Prepared fresh pair; batch launch remains disabled pending verification')
