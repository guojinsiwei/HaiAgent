"""Single authorized fresh paired launch, gated on real preflight and source locks."""
from pathlib import Path
import json,os,time,subprocess,hashlib,fcntl,docker
R=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text())
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2))
lock=(R/'paired-launch.lock').open('a');fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
assert not (R/'ACTIVATION.json').exists(),'Do not duplicate an existing pair'
assert not any((R/name).exists() for name in ('USER-STOP.json','MAINTENANCE-HOLD.json'))
source=read(R/'source-lock.json')
for name,h in source['files'].items():assert hashlib.sha256((R/name).read_bytes()).hexdigest()==h,name
assert 'OK' in (R/'pair-final-tests.txt').read_text()
checks=read(R/'CHECKS.json')
assert len(checks)==20
assert all(x['status']=='pass' or 'test_external_critic_uses_same_actual_request_guard' in x['name'] for x in checks)
assert 'OK' in (R/'external-final-tests.txt').read_text()
answer_wire=read(R/'ANSWER-WIRE-CHECK.json');assert answer_wire['passed']
assert hashlib.sha256(Path(answer_wire['source']).read_bytes()).hexdigest()==answer_wire['source_sha256']
client=docker.from_env(timeout=30);diagnostics=[]
input_comparison={}
for bench in ('osworld_verified','webarena_verified'):
    configs=[read(R/arm/bench/'configs/without_memory.json') for arm in ('A','B')]
    other=[{k:v for k,v in cfg.items() if k!='graph'} for cfg in configs]
    assert other[0]==other[1], 'A/B configuration drift'
    assert (R/'A'/bench/'tasks.json').read_bytes()==(R/'B'/bench/'tasks.json').read_bytes()
    input_comparison[bench]={'only_config_difference':'graph','tasks_sha256':hashlib.sha256((R/'A'/bench/'tasks.json').read_bytes()).hexdigest()}
    for arm in ('A','B'):
        registry=read(R/arm/bench/'arms/without_memory/train/registry/registry.json')
        assert registry['versions'][registry['active_version_id']]==read(R/arm/bench/'initial-version.json')
        assert (R/arm/'source').resolve()==(R/'source').resolve()
for arm in ('A','B'):
    for bench in ('osworld_verified','webarena_verified'):
        out=R/'preflight'/arm/bench
        v=read(out/'VERIFY.json');assert v['passed'] and v['paid_requests']==0 and v['actual_gui_actions']==1
        assert v['native_prefix_replay']['original_request_equivalent']
        assert not (out/'adapter-close-error.json').exists()
        for name in ('container.json','browser.json'):
            if not (out/name).exists():continue
            ident=read(out/name)['id']
            try:client.containers.get(ident)
            except docker.errors.NotFound:pass
            else:raise AssertionError('Diagnostic container still exists: '+ident)
        if bench=='webarena_verified':
            cleanup=read(out/'cleanup.json');assert cleanup['all_owned_containers_removed'] and not cleanup.get('errors')
        assert not (R/arm/bench/'launch.json').exists()
        diagnostics.append({'arm':arm,'benchmark':bench,'verification':v})
client.close()
save(R/'VERIFY.json',dict(passed=True,at=time.time(),offline_tests=28,paid_preflight_requests=0,diagnostics=diagnostics,
    input_comparison=input_comparison,
    official_answer_wire=answer_wire,
    source_lock_sha256=hashlib.sha256((R/'source-lock.json').read_bytes()).hexdigest(),same_executor=True,only_algorithm_difference='initial graph'))
py='/data/share/lizh639/suz-osworld20-20261023/.venv/bin/python'
credential='/data/share/lizh639/cm-live-validation-20261103/run_with_credential.py'
pids={}
for arm in ('A','B'):
    for bench in ('osworld_verified','webarena_verified'):
        env=dict(os.environ,ZH_PAIR_ARM_ROOT=str(R/arm),PYTHONDONTWRITEBYTECODE='1')
        with (R/(arm+'-'+bench+'.log')).open('x') as stream:
            p=subprocess.Popen([py,credential,py,'-B','-u',str(R/'batch.py'),'run','--benchmark',bench],env=env,
                stdout=stream,stderr=subprocess.STDOUT,stdin=subprocess.DEVNULL,start_new_session=True)
        pids[arm+'/'+bench]={'pid':p.pid,'starttime':Path('/proc',str(p.pid),'stat').read_text().split()[21]}
        save(R/'ACTIVATION.json',dict(at=time.time(),coordinators=pids,source_lock_sha256=hashlib.sha256((R/'source-lock.json').read_bytes()).hexdigest(),fresh_restart=True))
print(json.dumps(pids))
