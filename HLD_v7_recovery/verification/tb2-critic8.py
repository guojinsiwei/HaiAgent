"""Build the corrected V7 eight-task campaign from the sealed pilot infrastructure."""
import argparse
import base64
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import zlib

if 'pilot' not in globals():
    spec = importlib.util.spec_from_file_location('pilot', Path(__file__).with_name('tb2-pilot.py'))
    pilot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(pilot)

PRIOR = pilot.BASE.with_name('tb2-hld-v7-outcome-recovery-pilot2-20261202')
TARGET = PRIOR.with_name('tb2-hld-v7-critic8-20261202')
METHOD = 'HLD V7 outcome recovery with Critic requirement fix'
MODULES = tuple(sorted(pilot.REQUIRED | {'public-contract.mjs','full-integration.mjs'}))
check, read, save, file_hash, once = pilot.check, pilot.read, pilot.save, pilot.file_hash, pilot.rewrite_once


def runtime_bytes(archive):
    with tarfile.open(archive) as stream:
        return archive.stat().st_size + sum(m.size for m in stream if m.isfile())


def stage_tasks(root, selection):
    deps = root / 'dependencies'
    files, specs, reserves = {}, [], {}
    for task in selection['tasks']:
        name = task['name']
        parent = PRIOR.parent / task['campaign']
        index = read(parent / 'tasks.json')
        check(index['commit'] == pilot.COMMIT, 'Task revision drift: ' + name)
        spec = next(x for x in index['tasks'] if x['name'] == name)
        specs.append(spec)
        relative = 'official/tasks/' + name
        source = parent / 'dependencies'
        shutil.copytree(source / relative, deps / relative)
        expected = {k:v for k,v in read(source/'ready.json')['files'].items() if k.startswith(relative+'/')}
        observed = {p.relative_to(deps).as_posix():file_hash(p) for p in (deps/relative).rglob('*') if p.is_file()}
        check(observed == expected and observed[relative+'/instruction.md'] == task['instruction_sha256'], 'Task seal drift: ' + name)
        files.update(observed)
        cache = parent/'dependency-cache'/name
        target_cache = root/'dependency-cache'/name
        target_cache.mkdir(parents=True)
        for f in ['ready.json','dependencies.tar']:
            shutil.copy2(cache/f, target_cache/f)
        check(file_hash(target_cache/'ready.json') == task['cache_manifest_sha256'] and
              file_hash(target_cache/'dependencies.tar') == task['cache_archive_sha256'] ==
              read(target_cache/'ready.json')['archive_sha256'], 'Dependency cache drift: ' + name)
        check(spec['environment']['storage']=='10G', 'Unreviewed storage spec')
        reserves[name] = 11*2**30 + runtime_bytes(target_cache/'dependencies.tar')
        hist = task['history']
        original = Path(hist['trial'])
        check(original.is_relative_to(PRIOR.parent/hist['campaign']/'jobs'), 'Invalid historical path')
        check(file_hash(original/'result.json') == hist['result_sha256'] and
              file_hash(original/'agent/live/shared-state.json') == hist['usage_sha256'], 'Historical control drift')
    shutil.copy2(PRIOR/'dependencies/network_proxy.py', deps/'network_proxy.py')
    files['network_proxy.py'] = file_hash(deps/'network_proxy.py')
    check(files['network_proxy.py'] == read(PRIOR/'dependencies/ready.json')['files']['network_proxy.py'], 'Proxy drift')
    save(deps/'ready.json',dict(commit=pilot.COMMIT,files=files))
    save(root/'tasks.json',dict(benchmark='Terminal-Bench 2.0',commit=pilot.COMMIT,population=89,tasks=specs))
    return reserves


def patch_file(path, replacements):
    body = path.read_text()
    for before, after in replacements:
        body = once(body, before, after)
    path.write_text(body)


def apply_capacity(root, rows, reserves):
    shared = sum(runtime_bytes(root/n) for n in ('runtime-final.tar.gz','python-runtime.tar.gz','verifier-deps.tar.gz'))
    save(root/'disk-reservations.json', {name:value+shared for name,value in reserves.items()})
    cap = root/'tb_capacity_policy.py'
    patch_file(cap, [
        ('import os,shutil','import os,shutil,json\nfrom queue_policy import TERMINAL'),
        ('def choose(rows,active_arms,external):return candidates(rows,active_arms)',
         """def choose(rows,active_arms,external):
 if any(not r.get('preflight_ok') and r['state'] not in TERMINAL for r in rows):
  rows=[r for r in rows if not r.get('preflight_ok')]
 return candidates(rows,active_arms)"""),
        ('def space_ready(task,active):','def space_ready(task,active,offline):'),
        ('if len(active)>=2:return False',"""if len(active)>=8:return False
 reserves=json.loads((Path(__file__).parent/'disk-reservations.json').read_text())
 remaining=(15*2**30*(len(active)+1) if offline else reserves[task]+sum(reserves[e['row']['task']] for e in active.values()))"""),
        ('(12+15*(len(active)+1))*2**30','(12*2**30+remaining)')])
    patch_file(root/'queue_policy.py',[('sum(busy.values())>=2','sum(busy.values())>=8'),("busy[r['arm']]<1","busy[r['arm']]<8")])
    campaign=root/'campaign.py'
    body=campaign.read_text()
    with socket.socket() as proxy, socket.socket() as budget:
        proxy.bind(('0.0.0.0',0));budget.bind(('0.0.0.0',0))
        replacements=[(r'(?m)^PORT=\d+$','PORT='+str(proxy.getsockname()[1])),
                      (r'BudgetService\(ROOT,port=\d+\)','BudgetService(ROOT,port='+str(budget.getsockname()[1])+')')]
        for pattern,new in replacements:
            body,count=re.subn(pattern,new,body);check(count==1,'Ambiguous port binding')
    campaign.write_text(body)
    patch_file(campaign,[('if len(active)>=2:break','if len(active)>=8:break'),
                        ("space_ready(row['task'],active)", "space_ready(row['task'],active,not row.get('preflight_ok'))"),
                        ('total_trials=2,retry_batches=0,total_concurrency=2','total_trials=8,retry_batches=0,total_concurrency=8')])
    smoke = """import json
from pathlib import Path
from tb_capacity_policy import choose,space_ready
r=json.loads(Path('claimed-pending.json').read_text())['rows']
assert len(choose(r,[],[]))==8
r[0]['preflight_ok']=True
assert r[0] not in choose(r,[],[])
for i in r:i['preflight_ok']=True
assert len(choose(r,[],[]))==8 and not choose(r,['hld-old']*8,[])
assert not space_ready(r[0]['task'],dict.fromkeys(range(8)),False)
"""
    subprocess.run([str(root/'venv/bin/python'),'-B','-c',smoke],cwd=root,check=True)


def prepare(data):
    root = pilot.ROOT
    root.mkdir()
    seal=read(PRIOR/'ready.json')['files']
    for name,ref in seal.items():
        if name.endswith('.py') or name in ('python-runtime.tar.gz','verifier-deps.tar.gz'):
            check(file_hash(PRIOR/name)==ref, 'Prior seal drift: '+name)
            shutil.copy2(PRIOR/name,root/name)
    (root/'venv').symlink_to((PRIOR/'venv').resolve(),target_is_directory=True)
    selected=data['selection']
    tasks=[t['name'] for t in selected['tasks']]
    rows=[dict(task=n,arm='hld-old',stage='first',job='tb2-critic8-'+n,state='pending') for n in tasks]
    check(len(set(tasks))==len(rows)==8,'Expected eight unique tasks')
    reserves=stage_tasks(root,selected)
    opts=dict(pilot.OPTS,task_count=8,trial_count=8,concurrency=8,campaign_cny=160)
    save(root/'experiment.json',opts);save(root/'claimed-pending.json',dict(rows=rows))
    save(root/'historical-control.json',selected)
    profile=read(PRIOR/'budget-profile.json')
    check(all(profile.get(k)==v for k,v in pilot.PROFILE.items()),'Budget drift')
    profile.update(campaign_limit_microcny=160_000_000,jobs=[r['job'] for r in rows])
    save(root/'budget-profile.json',profile)
    protocol=read(PRIOR/'protocol.json')
    protocol.update(arms=[METHOD],selection=tasks,total_trials=8,max_trials_with_retry=8,paired_tasks=8,
                    concurrency={'total':8,'per_method':8},comparison=selected['selection'],experiment=opts,
                    historical_exposure='Historical trajectories on the first two tasks informed the repair.',
                    source_by_arm={'hld-old':METHOD})
    protocol['budget']['campaign_cny']=160
    save(root/'protocol.json',protocol)
    experiment=(root/'experiment.py').read_text().split('EXPECTED=')[0]
    experiment=once(experiment,"('hld-old','hld-new'),('first','first')","['hld-old']*8,['first']*8")
    (root/'experiment.py').write_text(experiment+f'EXPECTED={opts!r}\nTASKS={tasks!r}\n')
    patch_file(root/'agents.py',[('hld-v7-outcome-recovery','hld-v7-critic-requirements')])
    patch_file(root/'entry_probe.py',[("('plugin.mjs','full-task.mjs','outcome-recovery.mjs')",repr(MODULES))])
    pilot.build_runtime(data)
    apply_capacity(root,rows,reserves)
    save(root/'ready.json',dict(passed=True,files={p.name:file_hash(p) for p in root.iterdir() if p.is_file()}))


def configure():
    pilot.CANDIDATE=METHOD
    pilot.REQUIRED=set(MODULES)
    pilot.ROOT=TARGET
    pilot.prepare=prepare


def ssh(mode,payload):
    outer = Path(__file__)
    base = outer.with_name('tb2-pilot.py').read_text(encoding='utf8')
    wrapper = outer.read_text(encoding='utf8')
    script = "import types\npilot=types.ModuleType('pilot')\nexec("+repr(base)+",pilot.__dict__)\n"+wrapper
    blob=base64.b64encode(zlib.compress(script.encode())).decode()
    command="python3 -c \"import base64,zlib;exec(zlib.decompress(base64.b64decode('"+blob+"')))\" --remote-"+mode
    argv=['ssh','-T','-o','BatchMode=yes','-o','StrictHostKeyChecking=yes','-o','ConnectTimeout=12',
          '-i',str(Path.home()/'.ssh/cubestudio_notebook'),'lizh639@172.16.108.236',command]
    subprocess.run(argv,input=json.dumps(payload),text=True,check=True,timeout=900)


def main():
    configure()
    if len(sys.argv)==2 and sys.argv[1] in ('--remote-prepare','--remote-launch'):
        return pilot.remote(sys.argv[1].removeprefix('--remote-'))
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prepare', action='store_true')
    parser.add_argument('--start', action='store_true')
    args=parser.parse_args()
    # The two-episode pilot verifies the unchanged frozen baseline and policy overlays.
    data=pilot.local_bundle()
    hook=base64.b64decode(data['hook']).decode()
    hook=once(hook,"['plugin.mjs', 'full-task.mjs', 'outcome-recovery.mjs']",json.dumps(MODULES))
    data['hook']=base64.b64encode(hook.encode()).decode()
    data['selection']=read(Path(__file__).with_name('tb2-critic8-selection.json'))
    print(json.dumps({'tasks':[x['name'] for x in data['selection']['tasks']],'method':METHOD,
                      'concurrency':8,'task_cny':20,'budget_cny':160,
                      'changed_modules':{n:data['hashes'][n] for n in MODULES}}),flush=True)
    if args.prepare or args.start:
        # Recheck the source lock even if a previous invocation already prepared it.
        ssh('prepare',data)
    if args.start:
        key=(Path(__file__).resolve().parents[2]/'.runtime-secrets/taotoken-evolution-20261123.key').read_text().strip()
        check(key,'Credential missing')
        ssh('launch',dict(key=key,hashes=data['hashes']))


if __name__=='__main__':
    main()
