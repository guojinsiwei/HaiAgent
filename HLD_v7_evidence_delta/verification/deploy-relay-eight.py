"""Stage one sealed evidence-delta arm using the existing RelayCore trial runner."""
from pathlib import Path
import argparse
import fcntl
import hashlib
import io
import json
import shutil
import subprocess
import tarfile
import tempfile

HOME = Path('/mnt/sdb/home/lizh639')
PAIR = HOME/'tb2-compact-v7-paired-relaycore-34cfee32c0e3-20261205'
REPAIR = PAIR.with_name(PAIR.name+'-repair1')
ROOT = HOME/'tb2-evidence-delta-relaycore-94a507f7cd4e-20261206'
MOTHER = '6c3b426a130b829c14ad2a983536b436043f6f79a1916266bf0c7035c5699ff0'
VERSION = '94a507f7cd4e6ea54322295f643c2e439812cf600a853575c92d4f5c6575a4b6'
COMPACT = '34cfee32c0e30e361e336b560bfbb15f64ed498605253f509637552b4985cce1'
METHOD = 'HLD V7 Evidence Delta '+VERSION[:12]
TASKS = ('fix-git','rstan-to-pystan','schemelike-metacircular-eval','write-compressor',
         'db-wal-recovery','log-summary-date-ranges','prove-plus-comm','count-dataset-tokens')
ENDPOINT = 'https://api.relaycore.cn/v1/messages'


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream,'sha256').hexdigest()


def tree_hash(files):
    return digest(json.dumps(files, sort_keys=True, separators=(',', ':')).encode())


def patch(path, old, new):
    source = path.read_text()
    assert source.count(old) == 1, (path,old)
    path.write_text(source.replace(old,new,1))


def build_runtime(stage, bundle, old):
    assert tree_hash(old['sources']) == COMPACT
    with tarfile.open(bundle) as tar:
        lock = json.load(tar.extractfile('verification/source-lock.json'))
        assert lock['parent'] == MOTHER and lock['candidate'] == tree_hash(lock['files']) == VERSION
        assert len(lock['files']) == 44
        modules = {name:tar.extractfile('src/'+name).read() for name in lock['files']}
    assert {name:digest(data) for name,data in modules.items()} == lock['files']
    entry = dict(old,method=METHOD,sources=lock['files'])
    archive = stage/'hld-new.tar.gz'
    prefix = 'hld-old/src/'
    seen, pins = set(), False
    with tarfile.open(PAIR/'hld-new.tar.gz','r|gz') as src, tarfile.open(str(archive),'w|gz',compresslevel=2) as dest:
        for member in src:
            if not member.isfile():
                dest.addfile(member)
                continue
            body = src.extractfile(member).read()
            if member.name == 'kz/pilot-source-lock.json':
                proof = json.loads(body)
                assert proof['sources'] == old['sources'] and proof['method'] == old['method']
                proof.update(method=METHOD,sources=lock['files'])
                body = (json.dumps(proof,indent=2)+'\n').encode()
                pins = True
            elif member.name.startswith(prefix):
                name = member.name.removeprefix(prefix)
                assert name not in seen and digest(body) == old['sources'][name]
                seen.add(name)
                if name not in modules:
                    continue
                body = modules[name]
            member.size = len(body)
            dest.addfile(member,io.BytesIO(body))
        assert pins and seen == set(old['sources'])
        for name in sorted(set(modules)-seen):
            member = tarfile.TarInfo(prefix+name)
            member.mode = 0o644
            member.size = len(modules[name])
            dest.addfile(member,io.BytesIO(modules[name]))
    with tarfile.open(archive,'r|gz') as tar:
        actual = {}
        for member in tar:
            if member.isfile() and member.name.startswith(prefix):
                actual[member.name.removeprefix(prefix)] = digest(tar.extractfile(member).read())
        assert actual == lock['files']
    return entry


def deploy(bundle):
    assert not ROOT.exists(), ROOT
    seal = read(PAIR/'ready.json')
    assert seal['passed'] and all(sha(PAIR/n) == h for n,h in seal['files'].items())
    repaired = read(REPAIR/'timeout-fix.json')
    assert sha(REPAIR/'entry_harbor.py') == repaired['new_entry_sha256'] == 'dd554f9b620ded8741d90c6a93e5731713cc4e4410dcdf0dbc9e411c5d9a27a7'
    stage = Path(tempfile.mkdtemp(prefix='.tb2-evidence-delta-',dir=HOME))
    sealed = set(seal['files'])-{'hld-old.tar.gz','hld-new.tar.gz'}
    for name in sealed:
        shutil.copy2(PAIR/name,stage/name)
    shutil.copy2(REPAIR/'entry_harbor.py',stage/'entry_harbor.py')
    for name in ('dependencies','dependency-cache','image-cache','venv'):
        (stage/name).symlink_to((PAIR/name).resolve(),target_is_directory=True)
    shutil.copytree(PAIR/'environment-locks',stage/'environment-locks')
    smoke = read(PAIR/'smoke/result.json')
    assert smoke['passed'] and smoke['matchedToolResult'] and smoke['endpoint'] == ENDPOINT and smoke['model'] == 'deepseek-flash'
    (stage/'smoke').mkdir()
    write(stage/'smoke/result.json',smoke)
    source = read(PAIR/'algorithm-source-lock.json')['arms']['hld-new']
    entry = build_runtime(stage,bundle,source)
    sealed.add('hld-new.tar.gz')
    write(stage/'algorithm-source-lock.json',dict(entry,arms={'hld-new':entry}))
    assert [r['name'] for r in read(stage/'tasks.json')['tasks']] == list(TASKS)
    rows = [dict(task=task,arm='hld-new',stage='first',job='tb2-relay-evidence-delta-'+task,state='pending') for task in TASKS]
    write(stage/'claimed-pending.json',{'rows':rows})
    experiment = read(stage/'experiment.json')
    experiment.update(trial_count=8,campaign_cny=160)
    assert experiment == dict(task_count=8,trial_count=8,concurrency=8,solver_seconds=7200,
                              paid_attempts_per_arm_task=1,per_run_cny=20,campaign_cny=160)
    write(stage/'experiment.json',experiment)
    protocol = read(stage/'protocol.json')
    assert (protocol['endpoint'],protocol['model'],protocol['thinking'],protocol['temperature']) == (ENDPOINT,'deepseek-flash',False,0)
    protocol.pop('paired_tasks',None)
    protocol.update(arms=[METHOD],source_by_arm={'hld-new':METHOD},source_trees={'hld-new':VERSION},
                    candidate_source_tree=VERSION,parent_source_tree=MOTHER,total_trials=8,
                    max_trials_with_retry=8,concurrency={'total':8,'per_method':8},experiment=experiment,
                    comparison='Single evidence-delta arm on the existing RelayCore paired roster.')
    protocol['budget']['campaign_cny'] = 160
    write(stage/'protocol.json',protocol)
    budget = read(stage/'budget-profile.json')
    assert (budget['endpoint'],budget['model'],budget['requests_per_task'],budget['tools_per_task'],
            budget['max_output_tokens'],budget['task_limit_microcny'],budget['solver_seconds']) == (ENDPOINT,'deepseek-flash',400,600,16384,20_000_000,7200)
    budget.update(campaign_limit_microcny=160_000_000,jobs=[r['job'] for r in rows])
    write(stage/'budget-profile.json',budget)
    (stage/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda name: json.loads((root/name).read_text())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert [r['name'] for r in read('tasks.json')['tasks']]=={list(TASKS)!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
""")
    patch(stage/'campaign.py','PORT=33908','PORT=33910')
    patch(stage/'campaign.py','port=55908','port=55910')
    patch(stage/'campaign.py',"paired_tasks=len(read(ROOT/'tasks.json')['tasks']),total_trials=16","tasks=len(read(ROOT/'tasks.json')['tasks']),total_trials=8")
    patch(stage/'queue_policy.py',"busy[r['arm']]<4","busy[r['arm']]<8")
    patch(stage/'agents.py',"return 'hld-v7-compact'","return 'hld-v7-evidence-delta'")
    patch(stage/'agents.py',"return 'hld-v7-compact-keyless'","return 'hld-v7-evidence-delta-keyless'")
    patch(stage/'tb_capacity_policy.py','def external_rows():return []',"""def external_rows():
 from recovery import owned_alive
 rows=[]
 for p in Path(__file__).resolve().parent.parent.glob('tb2-*/health.json'):
  if p.parent==Path(__file__).resolve().parent:continue
  try:h=json.loads(p.read_bytes())
  except (OSError,ValueError):continue
  if owned_alive(h.get('supervisor_identity')):rows.extend(h.get('active',[]))
 return rows""")
    patch(stage/'tb_capacity_policy.py','return candidates(rows,active_arms)',
          "return candidates(rows,[*active_arms,*(['external']*len(external))])")
    patch(stage/'tb_capacity_policy.py','if len(active)>=8:return False',
          'external=len(external_rows())\n if len(active)+external>=8:return False')
    patch(stage/'tb_capacity_policy.py','(12*2**30+remaining)', '(12*2**30+remaining+external*15*2**30)')
    write(stage/'ready.json',{'passed':True,'files':{n:sha(stage/n) for n in sorted(sealed)}})
    subprocess.run([stage/'venv/bin/python','-B',stage/'campaign.py'],cwd=stage,check=True)
    subprocess.run([stage/'venv/bin/python','-B','-c',"""from types import SimpleNamespace as S
import agents, entry_harbor
assert agents.Compact.source_arm==agents.OfflineCompact.source_arm=='hld-new'
assert agents.Compact.arm==agents.OfflineCompact.arm=='hld-old'
entry_harbor.original=lambda _:900
for name in ('Compact','OfflineCompact'):
    assert entry_harbor.timeout(S(config=S(agent=S(import_path='agents:'+name,name=None)))) is None
"""],cwd=stage,check=True)
    write(stage/'validation.json',{'passed':True,'source_tree':VERSION,'mother':MOTHER,'selected':TASKS,
          'endpoint':ENDPOINT,'limits':experiment,'runtime_sha256':sha(stage/'hld-new.tar.gz'),
          'relay_smoke_source':str(PAIR/'smoke/result.json'),'timeout_entry_sha256':repaired['new_entry_sha256']})
    shutil.copy2(Path(__file__),stage/'deployment.py')
    stage.rename(ROOT)
    print(ROOT,flush=True)


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('bundle',type=Path)
    args=parser.parse_args()
    with (HOME/'.tb2-evidence-delta-relay-deploy.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        deploy(args.bundle)
