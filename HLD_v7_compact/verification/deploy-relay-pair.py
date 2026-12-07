"""Deploy the paired frozen V7 / Compact TB2 comparison on the authorized host."""
import argparse
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

HOME = Path('/mnt/sdb/home/lizh639')
ENV = HOME/'tb2-hld-v7-frozen-control8-20261203'
RELAY = HOME/'tb2-v7-relaycore-flash-eight-20261205'
RUNTIME = HOME/'tb2-v7-relaycore-path-tracing-retry-20261205'
ROOT = HOME/'tb2-compact-v7-paired-relaycore-34cfee32c0e3-20261205'
V7 = '7dbb64bfec26c4c5ad358a44ad39967841c331a613507589cf9f24a9efc60053'
COMPACT = '34cfee32c0e30e361e336b560bfbb15f64ed498605253f509637552b4985cce1'
BUNDLE = '326a5f97e78fbb1c631591058623242b3d89092e45a8b20444ebdcc3a3ed1ca5'
GUARD_PARENT = '630543d208a160e40aa7ef63f3baaa96c663e5781899c13c3765275ce00bc4c3'
TASKS = ['fix-git','rstan-to-pystan','schemelike-metacircular-eval','write-compressor',
         'db-wal-recovery','log-summary-date-ranges','prove-plus-comm','count-dataset-tokens']
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
ARMS = ['hld-old','hld-new']


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2) + '\n')


def sha_file(path):
    with path.open('rb') as file:
        return hashlib.file_digest(file,'sha256').hexdigest()


def sha(value):
    return hashlib.sha256(value).hexdigest()


def patch(path, changes):
    content = path.read_text()
    for old,new in changes:
        assert content.count(old) == 1, (path,old)
        content = content.replace(old,new)
    path.write_text(content)


def verify_seal(root):
    seal = read(root/'ready.json')
    assert seal.get('passed',True) and seal['files']
    for name,digest in seal['files'].items():
        assert sha_file(root/name) == digest, (root,name)
    return seal['files']


def runtime_files(stage, source_bundle, guard, guard_hash, original):
    assert sha_file(source_bundle) == BUNDLE and sha(guard) == guard_hash
    with tarfile.open(source_bundle) as tar:
        lock = json.load(tar.extractfile('verification/source-lock.json'))
        assert lock['candidate'] == COMPACT and lock['frozen_v7'] == V7
        modules = {n:tar.extractfile('src/'+n).read() for n in lock['files']}
        assert {n:sha(body) for n,body in modules.items()} == lock['files']
    updated = dict(original, method='HLD V7 Compact '+COMPACT[:12],sources=lock['files'])
    assert sha(json.dumps(original['sources'],separators=(',',':')).encode()) == V7
    assert sha(json.dumps(updated['sources'],separators=(',',':')).encode()) == COMPACT
    entries = dict(zip(ARMS,[original,updated]))
    source = RUNTIME/'hld-old.tar.gz'
    # Both lanes are generated from the same RelayCore runtime, in one pass.
    seen = set()
    with tarfile.open(source,'r|gz') as parent, tarfile.open(str(stage/'hld-old.tar.gz'),'w|gz',compresslevel=2) as old, tarfile.open(str(stage/'hld-new.tar.gz'),'w|gz',compresslevel=2) as new:
        for m in parent:
            data = parent.extractfile(m).read() if m.isfile() else None
            old_data = new_data = data
            if m.name=='kz/provider-guard.mjs':
                assert sha(data)==GUARD_PARENT
                old_data = new_data = guard
                seen.add(m.name)
            if m.name=='kz/pilot-source-lock.json':
                previous = json.loads(data)
                assert previous['sources']==original['sources'] and previous['method']==original['method']
                new_data = (json.dumps(dict(previous, sources=lock['files'],method=updated['method']),indent=2)+'\n').encode()
                seen.add(m.name)
            if m.name.startswith('hld-old/src/') and data is not None:
                n = m.name.removeprefix('hld-old/src/')
                assert sha(data)==original['sources'][n]
                new_data = modules[n]
                seen.add(n)
            for writer, value in ((old,old_data),(new,new_data)):
                if value is None:
                    writer.addfile(m)
                else:
                    m.size=len(value)
                    writer.addfile(m,io.BytesIO(value))
        assert seen == {'kz/provider-guard.mjs','kz/pilot-source-lock.json',*original['sources']}
        for n in sorted(set(modules)-set(original['sources'])):
            m = tarfile.TarInfo('hld-old/src/'+n)
            m.size=len(modules[n])
            new.addfile(m,io.BytesIO(modules[n]))
    for arm,entry in entries.items():
        with tarfile.open(stage/(arm+'.tar.gz'),'r|gz') as tar:
            sources = {}
            guard_ok = lock_ok = False
            for m in tar:
                if m.name.startswith('hld-old/src/') and m.isfile():
                    sources[m.name.removeprefix('hld-old/src/')]=sha(tar.extractfile(m).read())
                if m.name=='kz/pilot-source-lock.json':
                    proof=json.load(tar.extractfile(m))
                    lock_ok=proof['sources']==entry['sources'] and proof['method']==entry['method']
                if m.name=='kz/provider-guard.mjs':
                    guard_ok=sha(tar.extractfile(m).read())==guard_hash
            assert sources==entry['sources'] and lock_ok and guard_ok
    return entries


def deploy(bundle, guardfile, guard_hash):
    assert not ROOT.exists()
    files = set(verify_seal(RELAY))
    verify_seal(RUNTIME)
    verify_seal(ENV)
    assert ENV.joinpath('venv').resolve() == RELAY.joinpath('venv').resolve() or ENV.joinpath('venv/bin/python').is_file()
    stage=Path(tempfile.mkdtemp(prefix='.tb2-compact-v7-pair-',dir=HOME))
    for name in files - {'hld-old.tar.gz'}:
        shutil.copy2(RELAY/name,stage/name)
    configs=['tasks.json','disk-reservations.json','historical-control.json']
    for name in configs:
        shutil.copy2(ENV/name,stage/name)
    assert [r['name'] for r in read(stage/'tasks.json')['tasks']]==TASKS
    base_health=read(ENV/'health.json')['rows']
    assert {r['task'] for r in base_health if r.get('result',{}).get('reward') in (0.,1.)} == set(TASKS)
    shutil.copytree(ENV/'dependencies',stage/'dependencies',symlinks=True)
    proxy='network_proxy.py'
    shutil.copy2(RELAY/'dependencies'/proxy,stage/'dependencies'/proxy)
    deps=read(stage/'dependencies/ready.json')
    deps['files'][proxy]=sha_file(stage/'dependencies'/proxy)
    write(stage/'dependencies/ready.json',deps)
    verify_seal(stage/'dependencies')
    for folder in ('environment-locks','image-cache'):
        shutil.copytree(ENV/folder,stage/folder,symlinks=True)
    for task in TASKS:
        cache=stage/'dependency-cache'/task
        cache.mkdir(parents=True)
        folder=ENV/'dependency-cache'/task
        manifest=read(folder/'ready.json')
        assert sha_file(folder/'dependencies.tar')==manifest['archive_sha256']
        os.link(folder/'dependencies.tar',cache/'dependencies.tar')
        shutil.copy2(folder/'ready.json',cache/'ready.json')
    (stage/'venv').symlink_to((ENV/'venv').resolve(),target_is_directory=True)
    original=read(RUNTIME/'algorithm-source-lock.json')['arms']['hld-old']
    assert original['sources']==read(ENV/'algorithm-source-lock.json')['arms']['hld-old']['sources']
    entries=runtime_files(stage,bundle,guardfile.read_bytes(),guard_hash,original)
    write(stage/'algorithm-source-lock.json',dict(original,arms=entries))
    write(stage/'protocol-recovery-lock.json',{'frozen_guard_sha256':guard_hash,'parent_guard_sha256':GUARD_PARENT,
                                               'source':str(RUNTIME/'hld-old.tar.gz')})
    files.add('hld-new.tar.gz')
    rows=[]
    for wave in range(2):
        for i,task in enumerate(TASKS):
            arm=ARMS[(wave+i)%2]
            label='v7' if arm=='hld-old' else 'compact'
            rows.append(dict(task=task,arm=arm,stage='first',job='tb2-relay-pair-'+label+'-'+task,state='pending'))
    write(stage/'claimed-pending.json',dict(rows=rows))
    exp=read(ENV/'experiment.json')
    exp.update(trial_count=16,campaign_cny=320,concurrency=8)
    write(stage/'experiment.json',exp)
    protocol=read(ENV/'protocol.json')
    protocol.update(arms=[e['method'] for e in entries.values()],source_by_arm={k:v['method'] for k,v in entries.items()},
                    source_trees=dict(zip(ARMS,[V7,COMPACT])),candidate_source_tree=COMPACT,endpoint=ENDPOINT,
                    total_trials=16,max_trials_with_retry=16,concurrency={'total':8,'per_method':4},
                    experiment=exp,comparison='Paired fresh V7 and Compact, same guarded RelayCore route.',shared_provider_guard_sha256=guard_hash)
    protocol['budget']['campaign_cny']=320
    write(stage/'protocol.json',protocol)
    budget=read(RELAY/'budget-profile.json')
    assert (budget['endpoint'],budget['model'],budget['requests_per_task'],budget['tools_per_task'],
            budget['max_output_tokens'],budget['task_limit_microcny'],budget['solver_seconds'])==(ENDPOINT,'deepseek-flash',400,600,16384,20_000_000,7200)
    budget.update(campaign_limit_microcny=320_000_000,jobs=[r['job'] for r in rows])
    write(stage/'budget-profile.json',budget)
    (stage/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [t['name'] for t in read('tasks.json')['tasks']]=={TASKS!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    patch(stage/'campaign.py', [('PORT=33852','PORT=33908'),('port=55852','port=55908'),
          ('len(active)>=3','len(active)>=8'),('total_trials=8,retry_batches=0,total_concurrency=3','total_trials=16,retry_batches=0,total_concurrency=8'),
          ("else 'Recuris'","else 'Compact'")])
    patch(stage/'queue_policy.py',[('sum(busy.values())>=3','sum(busy.values())>=8'),("busy[r['arm']]<3","busy[r['arm']]<4")])
    patch(stage/'tb_capacity_policy.py',[('len(active)>=3','len(active)>=8')])
    patch(stage/'entry_harbor.py',[("'agents:OfflineRecuris')","'agents:OfflineRecuris','agents:Compact','agents:OfflineCompact')")])
    with (stage/'agents.py').open('a') as f:
        f.write("""
# source_arm selects the packed solver; arm keeps the identical V7 host configuration in both runs.
class Compact(Recuris):
    @staticmethod
    def name(): return 'hld-v7-compact'
class OfflineCompact(OfflineRecuris):
    @staticmethod
    def name(): return 'hld-v7-compact-keyless'
""")
    write(stage/'ready.json',dict(passed=True,files={n:sha_file(stage/n) for n in sorted(files)}))
    subprocess.run([stage/'venv/bin/python',stage/'campaign.py'],cwd=stage,check=True)
    shutil.copy2(Path(__file__),stage/'deployment.py')
    write(stage/'validation.json',dict(passed=True,selected=TASKS,limits=exp,per_method=4,source_trees=protocol['source_trees'],
          guard_sha256=guard_hash,source_bundle_sha256=BUNDLE,env_source=str(ENV),relay_runtime=str(RUNTIME),endpoint=ENDPOINT,
          archives={k:sha_file(stage/(k+'.tar.gz')) for k in ARMS},scheduled_jobs=[r['job'] for r in rows]))
    stage.rename(ROOT)
    print(ROOT,flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=Path)
    parser.add_argument('guard',type=Path)
    parser.add_argument('guard_hash')
    args=parser.parse_args()
    with (HOME/'.tb2-compact-v7-relay-deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        deploy(args.bundle,args.guard,args.guard_hash)
