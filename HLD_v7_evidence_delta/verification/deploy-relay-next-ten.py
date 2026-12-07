"""Stage ten previously unrun Evidence Delta tasks with official mother scores."""
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
HOME = Path('/mnt/sdb/home/lizh639')
PREFIX = 'tb2-evidence-delta-relaycore-94a507f7cd4e'
BASE = HOME/(PREFIX+'-extra10-20261206-retry2')
STABLE = HOME/'tb2-evidence-delta-94a507f7cd4e-relay-stability-v5-20261206'
TARGET = HOME/(PREFIX+'-next10-20261206')
TASKS = [
    'openssl-selfsigned-cert', 'path-tracing', 'polyglot-c-py', 'portfolio-optimization',
    'pytorch-model-recovery', 'regex-log', 'sparql-university', 'sqlite-db-truncate',
    'video-processing', 'raman-fitting',
]


def stage():
    spec=importlib.util.spec_from_file_location('previous_deploy',HERE/'deploy-relay-ten.py')
    common=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(common)
    common.TASKS=TASKS
    read,write,sha=common.read,common.write,common.sha
    assert not TARGET.exists()
    for prior in (HOME/(PREFIX+'-20261206'), HOME/(PREFIX+'-extra10-20261206'), BASE):
        health=read(prior/'health.json')
        assert health['state']=='finished' and not health['active']
        assert set(TASKS).isdisjoint(row['task'] for row in health['rows'])
    gate=read(STABLE/'offline-passed.json')
    assert gate['passed'] and gate['max_inflight']==4 and gate['workers']==8
    assert all(sha(STABLE/name)==value for name,value in gate['files'].items())
    live=read(STABLE/'live/result.json')
    assert live['runtime_sha256']==gate['files']['hld-new.tar.gz'] and live['observed_peak']==4
    mother=common.MOTHER
    assert read(mother/'protocol.json')['source_trees']['hld-new']==common.MOTHER_TREE
    history={row['task']:row for row in read(mother/'health.json')['rows']}
    assert all(history[t]['result']['reward'] in (0,1) for t in TASKS)
    pins=common.verify_seal(BASE)
    root=Path(tempfile.mkdtemp(prefix='.tb2-relay-next10-',dir=HOME))
    for name in pins:
        src=(STABLE if name in gate['files'] else BASE)/name
        if name.endswith('.tar.gz'):
            os.link(src,root/name)
        else:
            shutil.copy2(src,root/name)
    (root/'venv').symlink_to((BASE/'venv').resolve(),target_is_directory=True)
    shutil.copytree(BASE/'smoke',root/'smoke')
    common.prepare_environment(root)
    tasks=read(mother/'tasks.json')
    catalog={row['name']:row for row in tasks['tasks']}
    tasks['tasks']=[catalog[t] for t in TASKS]
    write(root/'tasks.json',tasks)
    reserve=read(mother/'disk-reservations.json')
    write(root/'disk-reservations.json',{t:reserve[t] for t in TASKS})
    rows=[dict(task=t,arm='hld-new',stage='first',job='tb2-relay-evidence-delta-next10-'+t,state='pending') for t in TASKS]
    write(root/'claimed-pending.json',dict(rows=rows))
    profile=read(BASE/'budget-profile.json')
    assert (profile['endpoint'],profile['model'],profile['requests_per_task'],profile['tools_per_task'],
         profile['solver_seconds'],profile['max_output_tokens'],profile['task_limit_microcny'])==(
         common.ENDPOINT,'deepseek-flash',400,600,7200,16384,20_000_000)
    profile.update(jobs=[row['job'] for row in rows],campaign_limit_microcny=200_000_000)
    write(root/'budget-profile.json',profile)
    exp=read(BASE/'experiment.json')
    assert exp['concurrency']==8 and exp['paid_attempts_per_arm_task']==1
    exp.update(task_count=10,trial_count=10,campaign_cny=200)
    write(root/'experiment.json',exp)
    protocol=read(BASE/'protocol.json')
    assert protocol['source_trees']=={'hld-new':common.VERSION}
    assert (protocol['endpoint'],protocol['model'],protocol['thinking'],protocol['temperature'])==(
        common.ENDPOINT,'deepseek-flash',False,0)
    protocol.pop('replaces_engineering_failures_from',None)
    protocol.update(selection=TASKS,experiment=exp,total_trials=10,max_trials_with_retry=10,
        model_request_concurrency=4,comparison='Ten new Evidence Delta tasks with official mother scores.',
        shared_provider_guard_sha256=gate['runtime_changes']['kz/provider-guard.mjs'])
    protocol['budget']['campaign_cny']=200
    write(root/'protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={TASKS!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    for old,new in [('PORT=33915','PORT=33916'),('port=55915','port=55916'),
                    ('total_trials=8,retry_batches=0','total_trials=10,retry_batches=0')]:
        common.patch(root/'campaign.py',old,new)
    write(root/'ready.json',{'passed':True,'files':{name:sha(root/name) for name in pins}})
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True)
    write(root/'validation.json',dict(passed=True,selection=TASKS,offline_transport=gate,
        prior_live_transport_gate_passed=live['passed'],request_limit=4,workers=8,
        historical={t:{'score':history[t]['result']['reward'],'engineering_clean':history[t]['result']['engineering_clean']} for t in TASKS}))
    shutil.copy2(Path(__file__),root/'deployment.py')
    root.rename(TARGET)
    print(TARGET,flush=True)


if __name__=='__main__':
    with (HOME/'.tb2-evidence-relay-next10.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
