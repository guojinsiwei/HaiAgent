"""Build the paired study on surf3 from previously locked official TB2 files."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tomllib

HERE = Path(__file__).resolve().parent
BASE = Path('/mnt/data3/surf3')
DEST = BASE / 'tb2-delta2-monitor12-20261213'
PROJECT = HERE / 'project'
PILOT = BASE / 'tb2-delta2-route-pilot-20261213'
SUPPLEMENT = 'tb2-delta-recuris-paired36-relaycore-20261206-surf3-royalcore-recuris'
TASKS = {
    'cancel-async-tasks': SUPPLEMENT,
    'extract-elf': 'tb2-gpt69-surf3-1207-r2',
    'prove-plus-comm': SUPPLEMENT,
    'multi-source-data-merger': SUPPLEMENT,
    'polyglot-c-py': SUPPLEMENT,
    'gpt2-codegolf': 'tb2-delta-recuris-paired36-relaycore-20261206-surf3',
    'bn-fit-modify': SUPPLEMENT,
    'sqlite-db-truncate': SUPPLEMENT,
    'make-doom-for-mips': 'tb2-ds89-pair-surf-1207-r2',
    'count-dataset-tokens': 'tb2-gpt69-count-surf3-ab40-align1208',
    'sqlite-with-gcov': SUPPLEMENT,
    'write-compressor': SUPPLEMENT,
}


def read(path):
    return json.loads(path.read_bytes())


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + '\n')


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def fingerprint(doc):
    keys = ('Cmd','Entrypoint','Env','WorkingDir','User','Volumes','ExposedPorts','Healthcheck')
    config = {k:doc['Config'].get(k) for k in keys}
    if config['User'] == '':
        config['User'] = None
    body = dict(rootfs=doc['RootFS'], arch=doc['Architecture'], os=doc['Os'], config=config)
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


def prepare_cache(cache):
    manifest = read(PILOT/'tasks.json')
    tasks, seals, reserves, receipts = [], {}, {}, {}
    for task, donor in TASKS.items():
        old = BASE / donor
        assert read(old/'tasks.json')['commit'] == manifest['commit']
        prefix = 'official/tasks/' + task + '/'
        old_seal = read(old/'dependencies/ready.json')
        assert old_seal['passed']
        files = {n:h for n,h in old_seal['files'].items() if n.startswith(prefix)}
        assert prefix+'task.toml' in files and prefix+'instruction.md' in files
        assert any(n.startswith(prefix+'tests/') for n in files)
        for name, expected in files.items():
            src, dst = old/'dependencies'/name, cache/'dependencies'/name
            assert digest(src) == expected, str(src)
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
        task_file = cache/'dependencies'/prefix/'task.toml'
        spec = tomllib.loads(task_file.read_text())
        image = spec['environment']['docker_image']
        admission = old/'image-admissions'/(task+'.json')
        if admission.exists():
            img = read(admission)['image']
        else:
            img = 'tb2-paired36-frozen.local/task/' + task + ':20251031'
        inspected = json.loads(subprocess.check_output(['docker','image','inspect',img]))[0]
        fp = fingerprint(inspected)
        lock_root = BASE/'tb2-ds89-pair-surf-1207-r3-align1208' if task == 'make-doom-for-mips' else old
        lock = read(lock_root/'environment-locks'/(task+'.json'))
        assert fp in lock['images']['main'], (task, img)
        if img != image:
            data = task_file.read_text()
            assert data.count('"'+image+'"') == 1
            task_file.write_text(data.replace('"'+image+'"','"'+img+'"'))
        seals.update(files)
        seals[prefix+'task.toml'] = digest(task_file)
        info = dict(task=task,image=img,image_id=inspected['Id'])
        write(cache/'image-admissions'/(task+'.json'), dict(**info,fingerprint=fp))
        write(cache/'image-cache'/task/'ready.json',dict(**info,ready=True,source='verified_frozen_layer_config'))
        write(cache/'environment-locks'/(task+'.json'),lock)
        deps = cache/'dependency-cache'/task
        deps.parent.mkdir(exist_ok=True)
        deps.symlink_to((old/'dependency-cache'/task).resolve(strict=True))
        assert (deps/'dependencies.tar').is_file()
        env = {**spec['environment'], 'docker_image':img}
        row = dict(name=task,category=spec['metadata']['category'],difficulty=spec['metadata']['difficulty'],
                   environment=env,agent=spec['agent'],verifier=spec['verifier'])
        tasks.append(row)
        # Same reservation calculation as the frozen campaign.disk_need().
        size_gib = float(str(env.get('storage','10G')).upper().removesuffix('IB').removesuffix('B').removesuffix('G'))
        reserves[task] = max(12*2**30, 2*int(env.get('storage_mb',size_gib*1024))*2**20,
                             read(old/'disk-reservations.json').get(task,0))
        receipts[task] = dict(source=donor,environmentLockSource=lock_root.name,officialTaskToml=files[prefix+'task.toml'],
                              installedTaskToml=seals[prefix+'task.toml'],fingerprint=fp,image_id=inspected['Id'])
    write(cache/'tasks.json',{**manifest,'tasks':tasks})
    write(cache/'disk-reservations.json',reserves)
    write(cache/'dependencies/ready.json',dict(passed=True,files=seals))
    write(cache/'source-receipts.json',receipts)


def main():
    if DEST.exists():
        raise RuntimeError(f'Campaign already exists: {DEST}')
    sys.path.insert(0,str(PROJECT/'scripts'))
    module = importlib.util.spec_from_file_location('tb2stage',PROJECT/'scripts/stage-tb2.py')
    stage = importlib.util.module_from_spec(module)
    module.loader.exec_module(stage)
    old = read(HERE/'parent-study.json')
    excluded = set(old['development'] + old['heldout'] + old['previouslyExposed'])
    for filename in BASE.glob('tb2-*delta2*/protocol.json'):
        excluded.update(read(filename).get('selection',[]))
    assert set(TASKS).isdisjoint(excluded)
    _, source_hash = stage.source_hashes(stage.source_modules(PROJECT))
    assert source_hash == old['sourceHash'], 'Delta source differs from the previous study'
    design = dict(tasks=list(TASKS),excluded=sorted(excluded),sourceHash=source_hash,
                  policy={'version':2,'stallThreshold':3},arms=['monitor-on','monitor-off'],
                  primary=['paired official pass counts and task-level gains/losses','physical total tokens across all scored pairs'],
                  secondary=['jointly passed tokens','Monitor and Planner tokens','physical call and version coverage'],
                  start='fresh task for each arm; no stored Monitor verdicts',attemptsPerCell=1)
    design['studyId'] = stage.digest(stage.compact(design))
    write(HERE/'monitor-study.json',design)
    import tempfile
    cache = Path(tempfile.mkdtemp(prefix='official-cache-',dir=HERE))
    prepare_cache(cache)
    print(stage.stage(stage.TEMPLATE,PROJECT,HERE,'monitor',DEST,task_cache=cache),flush=True)
    import pin
    pin.install(DEST)
    subprocess.run([DEST/'venv/bin/python','-B','-c','import campaign; campaign.validate()'],cwd=DEST,check=True)
    print('SEALED', DEST, flush=True)


if __name__ == '__main__':
    main()
