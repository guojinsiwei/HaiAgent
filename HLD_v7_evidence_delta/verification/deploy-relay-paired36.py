"""Deploy a 36-task first-exposure cohort for Delta and a paired frozen Recuris."""
import collections
import fcntl
import hashlib
import io
import itertools
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile


HOME = Path('/mnt/sdb/home/lizh639')
DELTA = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-next10-20261206-recovery1'
RECURIS = HOME/'tb2-recuris-control8-20261203'
TARGET = HOME/'tb2-delta-recuris-paired36-relaycore-20261206'
ENDPOINT = 'https://api.relaycore.cn/v1/messages'
RECURIS_VERSION = '64b623381cde988b4b1a21cca2ebdb3537564595a00fb72dbfa18cf0131253f9'
SOURCES = {
    'tb2-hld-recuris39-20261021': [
        'build-pmars','caffe-cifar-10','circuit-fibsqrt','compile-compcert',
        'configure-git-webserver','custom-memory-heap-crash','fix-ocaml-gc',
        'git-multibranch','gpt2-codegolf','install-windows-3.11','large-scale-text-editing',
        'llm-inference-batching-scheduler','mailman','mcmc-sampling-stan',
        'modernize-scientific-stack','nginx-request-logging','path-tracing-reverse',
        'polyglot-rust-c','pypi-server','qemu-startup','reshard-c4-data',
    ],
    'tb2-hld-recuris50-20261020': [
        'adaptive-rejection-sampler','build-pov-ray','hf-model-inference','make-mips-interpreter',
        'merge-diff-arc-agi-task','mteb-leaderboard','mteb-retrieve','pytorch-model-cli',
        'qemu-alpine-ssh','query-optimize','regex-chess','sam-cell-seg','torch-pipeline-parallelism',
        'torch-tensor-parallelism','train-fasttext',
    ],
}


def read(path):
    return json.loads(path.read_bytes())


def write(path,value):
    path.write_text(json.dumps(value,indent=2)+'\n')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def replace(text,old,new):
    assert text.count(old)==1,old
    return text.replace(old,new,1)


def pack_recuris(root):
    copy={
        'kz/provider-guard.mjs','kz/relay-recovery.mjs','kz/relay-h2.mjs',
        'kz/relay-tls-groups.mjs','kz/route-audit.mjs','kz/route.patch.yml',
    }
    common={
        'node/bin/node','kz/shared-budget.mjs','kz/spending-client.mjs','kz/messages-protocol.mjs',
        'kz/config/common.patch.yml','kz/.runtime/transport.patch.yml',
        'kz/node_modules/@deepseek-ai/dsh-llm-deepseek/lib/index.js',
    }
    frozen=read(RECURIS/'algorithm-source-lock.json')['arms']['recuris']
    assert frozen['sources']['recuris-dsh/src/plugin.mjs']==RECURIS_VERSION
    with tarfile.open(DELTA/'hld-new.tar.gz','r|gz') as a:
        identical={}
        shared={}
        for t in a:
            if t.name in copy:
                shared[t.name]=a.extractfile(t).read()
            if t.name in common:
                identical[t.name]=digest(a.extractfile(t).read())
    assert set(shared)==copy and set(identical)==common
    target=root/'recuris.tar.gz'
    sources={}
    audited=set()
    overwritten=set()
    with tarfile.open(RECURIS/'recuris.tar.gz','r|gz') as src, tarfile.open(str(target),'w|gz',compresslevel=2) as out:
        for t in src:
            n=t.name
            data=src.extractfile(t) if t.isfile() else None
            new=None
            if n in shared:
                overwritten.add(n)
                new=shared[n]
            elif n in common or n in frozen['sources'] or n=='kz/pilot-source-lock.json':
                raw=data.read()
                if n in common:
                    assert digest(raw)==identical[n],n
                    audited.add(n)
                if n in frozen['sources']:
                    sources[n]=digest(raw)
                if n=='kz/pilot-source-lock.json':
                    embedded=json.loads(raw)
                    assert embedded['sources']==frozen['sources'] and embedded['method']==frozen['method']
                data=io.BytesIO(raw)
            elif n=='kz/container-run.mjs':
                raw=data.read().decode().replace('TAOTOKEN_API_KEY','RELAYCORE_API_KEY')
                raw=replace(raw,'https://api.taotoken.net/token/v1/messages',ENDPOINT)
                raw=replace(raw,"'--use-env-proxy','--import','/opt/kz/tb2-source-proof.mjs'",
                    "'--use-env-proxy','--import','/opt/kz/relay-tls-groups.mjs','--import','/opt/kz/tb2-source-proof.mjs'")
                new=raw.encode()
            if new is not None:
                t.size=len(new)
                data=io.BytesIO(new)
            out.addfile(t,data)
        for path in copy-overwritten:
            contents=shared[path]
            entry=tarfile.TarInfo(path)
            entry.size=len(contents)
            out.addfile(entry,io.BytesIO(contents))
    assert sources==frozen['sources'] and audited==common
    return frozen,dict(identical=identical, shared={n:digest(v) for n,v in shared.items()})


def environment(root, protocol):
    dep=root/'dependencies'
    dep.mkdir()
    proxy=DELTA/'dependencies/network_proxy.py'
    proxy_hash=read(proxy.parent/'ready.json')['files'][proxy.name]
    assert sha(proxy)==proxy_hash
    shutil.copy2(proxy,dep/proxy.name)
    files={proxy.name:proxy_hash}
    (root/'environment-locks').mkdir()
    task_definitions={}
    reserves={}
    for source, group in SOURCES.items():
        parent=HOME/source
        assert read(parent/'protocol.json')['commit']==protocol['commit']
        catalog={d['name']:d for d in read(parent/'tasks.json')['tasks']}
        original=read(parent/'dependencies/ready.json')['files']
        for task in group:
            n='official/tasks/'+task
            shutil.copytree(parent/'dependencies'/n,dep/n,symlinks=True)
            task_files={k:v for k,v in original.items() if k.startswith(n+'/')}
            assert task_files and all(sha(dep/k)==v for k,v in task_files.items()),task
            assert set(task_files)=={f.relative_to(dep).as_posix() for f in (dep/n).rglob('*') if f.is_file()},task
            files.update(task_files)
            lock=task+'.json'
            shutil.copy2(parent/'environment-locks'/lock,root/'environment-locks'/lock)
            original_image=parent/'image-cache'/task
            shutil.copytree(original_image,root/'image-cache'/task)
            ready=read(original_image/'ready.json')
            assert ready['ready'] and ready['task']==task
            cache=parent/'dependency-cache'/task
            target=root/'dependency-cache'/task
            target.mkdir(parents=True)
            keep=read(cache/'ready.json')
            assert sha(cache/'dependencies.tar')==keep['archive_sha256'],task
            os.link(cache/'dependencies.tar',target/'dependencies.tar')
            shutil.copy2(cache/'ready.json',target/'ready.json')
            definition=catalog[task]
            task_definitions[task]=definition
            storage=float(str(definition['environment'].get('storage','10G')).rstrip('Gg'))
            reserves[task]=max(12*2**30+2*keep['bytes'],int(storage)*2**30)
    write(dep/'ready.json',dict(passed=True,files=files))
    write(root/'disk-reservations.json',reserves)
    return task_definitions


def stage():
    assert not TARGET.exists()
    tasks=[t for group in SOURCES.values() for t in group]
    assert len(tasks)==len(set(tasks))==36
    seen={x['task'] for p in HOME.glob('tb2-evidence-delta-relaycore-94a507f7cd4e*/health.json') for x in read(p)['rows']}
    assert not set(tasks)&seen
    for source in (DELTA,RECURIS):
        h=read(source/'health.json')
        assert h['state']=='finished' and not h['active']
        pins=read(source/'ready.json')['files']
        assert all(sha(source/n)==v for n,v in pins.items())
    pins=set(read(DELTA/'ready.json')['files'])
    root=Path(tempfile.mkdtemp(prefix='.tb2-delta-recuris36-',dir=HOME))
    for n in pins:
        if n.endswith('.tar.gz'):
            os.link(DELTA/n,root/n)
        else:
            shutil.copy2(DELTA/n,root/n)
    pins.add('recuris.tar.gz')
    (root/'venv').symlink_to((DELTA/'venv').resolve(),target_is_directory=True)
    shutil.copytree(DELTA/'smoke',root/'smoke')
    recuris,shared=pack_recuris(root)
    algo=read(root/'algorithm-source-lock.json')
    delta=algo['arms']['hld-new']
    write(root/'algorithm-source-lock.json',dict(algo,arms={'hld-new':delta,'recuris':recuris}))
    protocol=read(root/'protocol.json')
    assert (protocol['endpoint'],protocol['model'],protocol['temperature'],protocol['thinking'])==(ENDPOINT,'deepseek-flash',0,False)
    task_catalog=environment(root,protocol)
    # Alternate source blocks as well as the order of the two methods in each pair.
    split=list(SOURCES.values())
    selected=[n for pair in itertools.zip_longest(*split) for n in pair if n is not None]
    assert len(selected)==36
    definitions=read(root/'tasks.json')
    definitions['tasks']=[task_catalog[t] for t in selected]
    write(root/'tasks.json',definitions)
    arms=['hld-new','recuris']
    rows=[dict(task=t,arm=a,stage='first',job=f'tb2-delta-recuris36-{i+1:02d}-{a}-{t}',state='pending')
          for i,t in enumerate(selected) for a in (arms if i%2==0 else arms[::-1])]
    assert collections.Counter(x['arm'] for x in rows)=={a:36 for a in arms}
    write(root/'claimed-pending.json',dict(rows=rows))
    profile=read(root/'budget-profile.json')
    assert (profile['task_limit_microcny'],profile['max_output_tokens'],profile['requests_per_task'],
        profile['tools_per_task'],profile['solver_seconds'])==(20_000_000,16384,400,600,7200)
    profile.update(jobs=[x['job'] for x in rows],campaign_limit_microcny=1_440_000_000)
    write(root/'budget-profile.json',profile)
    exp=read(root/'experiment.json')
    exp.update(task_count=36,trial_count=72,campaign_cny=1440)
    write(root/'experiment.json',exp)
    protocol['budget']['campaign_cny']=1440
    version=protocol['source_trees']['hld-new']
    protocol.update(selection=selected,experiment=exp,total_trials=72,max_trials_with_retry=72,
        arms=[delta['method'],recuris['method']],source_trees={'hld-new':version,'recuris':RECURIS_VERSION},
        source_by_arm={'hld-new':delta['method'],'recuris':recuris['method']},model_request_concurrency=4,
        concurrency={'total':8,'per_method':4},comparison='Same 36 first-exposure Delta tasks and one fresh run per method.')
    for field in ('source_campaign','recovered_attempts','historical_campaign'):
        protocol.pop(field,None)
    write(root/'protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={exp!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={selected!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    with (root/'agents.py').open('a') as f:
        f.write("""
class FrozenRecuris(PairAgent):
    arm='recuris'
    source_arm='recuris'
    @staticmethod
    def name():return 'recuris-frozen'

class OfflineFrozenRecuris(OfflineHLD):
    arm='recuris'
    source_arm='recuris'
    @staticmethod
    def name():return 'recuris-frozen-keyless'
""")
    mutations={
        'campaign.py': [('PORT=33917','PORT=33919'),('port=55917','port=55919'),
            ('total_trials=5,retry_batches=0','total_trials=72,retry_batches=0'),
            ("('HLD' if row['arm']=='hld-old' else 'Compact')","('FrozenRecuris' if row['arm']=='recuris' else 'Compact')"),
            ("CAMPAIGN_BUDGET_ARM='kz')","CAMPAIGN_BUDGET_ARM='dsh' if row['arm']=='recuris' else 'kz')")],
        'queue_policy.py':[("ARMS=('hld-old','hld-new')","ARMS=('hld-new','recuris')"),
            ("busy[r['arm']]<8","busy[r['arm']]<4")],
        'spending.py': [("WHERE state='reserved'\").fetchone()[0] >= 3:","WHERE state='reserved'\").fetchone()[0] >= 4:")],
        'tb_capacity_policy.py': [(""" if any(not r.get('preflight_ok') and r['state'] not in TERMINAL for r in rows):
  rows=[r for r in rows if not r.get('preflight_ok')]
 return candidates(rows,[*active_arms,*(['external']*len(external))])""", """ # Preflight both methods on a task before paying for either.
 waiting={r['task'] for r in rows if r['state'] not in TERMINAL and not r.get('preflight_ok')}
 admitted=Path(__file__).resolve().parent/'image-admissions'
 eligible=[r for r in rows if (admitted/(r['task']+'.json')).is_file()
           and (not r.get('preflight_ok') or r['task'] not in waiting)]
 return candidates(eligible,[*active_arms,*(['external']*len(external))])""")],
    }
    for filename, edits in mutations.items():
        p=root/filename
        text=p.read_text()
        for old,new in edits:
            text=replace(text,old,new)
        p.write_text(text)
    (root/'image-admissions').mkdir()
    shutil.copy2(Path(__file__).with_name('pair-image-warm.py'),root/'pair-image-warm.py')
    pins.add('pair-image-warm.py')
    write(root/'ready.json',dict(passed=True,files={n:sha(root/n) for n in sorted(pins)}))
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True)
    write(root/'validation.json',dict(passed=True,selected=selected,novel_to_delta=36,shared=shared,
        source_versions=protocol['source_trees'],worker_concurrency=8,request_concurrency=4))
    shutil.copy2(Path(__file__),root/'deployment.py')
    root.rename(TARGET)
    print(TARGET,flush=True)


if __name__=='__main__':
    with (HOME/'.tb2-delta-recuris-paired36.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        stage()
