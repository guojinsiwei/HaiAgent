"""Stage frozen Delta and delta2 in the same native Harbor campaign."""
from pathlib import Path
import hashlib
import io
import json
import shutil
import subprocess
import sys
import tarfile
import tempfile

HOME = Path('/mnt/data3/surf3')
TEMPLATE = HOME/'tb2-ds89-pair-surf-1207-r3-align1208'
DATA = HOME/'tb2-delta-recuris-paired36-relaycore-20261206-surf3'
ROOT = HOME/'tb2-delta-delta2-paired8-royalcore-20261210-r2'
PARENT = '5e342ae55aae10e97072474955bff3b8477b6f23769db232f3a8515978853bb6'
ARCHIVE = '509a9403250caef81e71543a4da9f22d21d40ddb1babcb82adf8359a683bcc5c'
ENGINE = 'a11aff7108d2f9fa4d466ca9b92d3d55299408524cfb8366fcc80d4b5f67eecf'
PROGRAM = '68a871da250e896e41fb6fb357fdfd6cca69fc843b67be1cb9ca82f4b20e05f4'
TASKS = ('circuit-fibsqrt','fix-ocaml-gc','large-scale-text-editing','llm-inference-batching-scheduler',
         'make-mips-interpreter','path-tracing-reverse','polyglot-rust-c','query-optimize')
ENDPOINT = 'https://api.relaycore.cn/v1/messages'


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.write_text(json.dumps(value, indent=2)+'\n', encoding='utf-8')


def canonical(value, sort=False):
    return json.dumps(value, sort_keys=sort, separators=(',', ':')).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def patch(path, old, new):
    body = path.read_text()
    if body.count(old) != 1:
        raise ValueError(f'Patch does not match frozen file {path.name}: {old}')
    path.write_text(body.replace(old,new,1))


def add_file(archive, name, content):
    member = tarfile.TarInfo(name)
    member.mode = 0o644
    member.size = len(content)
    archive.addfile(member, io.BytesIO(content))


def make_child(root, parent, modules, program, child):
    prefix = 'hld-old/src/'
    seen = set()
    pinned = False
    with tarfile.open(TEMPLATE/'hld-new.tar.gz','r|gz') as original, \
         tarfile.open(str(root/'delta2.tar.gz'),'w|gz',compresslevel=2) as output:
        for member in original:
            if not member.isfile():
                output.addfile(member)
                continue
            data = original.extractfile(member).read()
            if member.name == 'kz/pilot-source-lock.json':
                lock = json.loads(data)
                assert lock['sources'] == parent['sources'] and lock['method'] == parent['method']
                lock.update(method=child['method'], sources=child['sources'])
                data = canonical(lock)
                pinned = True
            elif member.name.startswith(prefix):
                name = member.name.removeprefix(prefix)
                assert digest(data) == parent['sources'][name] and name not in seen
                data = modules[name]
                seen.add(name)
            member.size = len(data)
            output.addfile(member,io.BytesIO(data))
        assert pinned and seen == set(parent['sources'])
        for name in sorted(set(modules)-seen):
            add_file(output,prefix+name,modules[name])
        add_file(output,'kz/delta2-program.json',canonical(program))


def stage(payload):
    assert not ROOT.exists(), ROOT
    assert sha(TEMPLATE/'hld-new.tar.gz') == ARCHIVE
    template = read(TEMPLATE/'ready.json')
    assert template['passed']
    parent = read(TEMPLATE/'algorithm-source-lock.json')['arms']['hld-new']
    assert digest(canonical(parent['sources'], sort=True)) == PARENT
    files = {file.name:file.read_bytes() for file in sorted((payload/'src').glob('*.mjs'))}
    sums = {name:digest(data) for name,data in files.items()}
    assert digest(canonical(list(sums.items()))) == ENGINE
    assert {name for name in parent['sources'] if sums[name]!=parent['sources'][name]} == {
        'full-integration.mjs','plugin.mjs','semantic-planner.mjs'}
    program = read(payload/'program.json')
    assert digest(canonical(program['workflow'])) == program['id'] == PROGRAM
    candidate = read(payload/'candidate.json')
    excluded = sorted(set(candidate['excludedTaskIds']) | {
        item['taskId'] for item in read(payload/'historical-replay.json')['runs']})
    assert candidate['id'] == PROGRAM and not set(TASKS).intersection(excluded)
    child = dict(parent, method='delta2 first-generation workflow '+PROGRAM[:12], sources=sums)
    validation_id = digest(canonical([PARENT,PROGRAM,TASKS]))

    root = Path(tempfile.mkdtemp(prefix='.tb2-delta2-paired8-',dir=HOME))
    core = ('agents.py','budget_classification.py','campaign.py','dispatch.py','ensure_cache.py',
            'entry_harbor.py','entry_probe.py','host_agent.py','image_readiness.py','lifecycle_guard.py',
            'model_proxy.py','queue_policy.py','receipts.py','recovery.py','spending.py','storage.py',
            'submission_snapshot.py','supplement_capacity.py','surf3_sidecar.py','tb2_native_limit.py',
            'tb_capacity_policy.py','trial_runner.py','verifier_setup.py','warm_dependencies.py')
    for name in core:
        assert sha(TEMPLATE/name)==template['files'][name], name
        shutil.copy2(TEMPLATE/name,root/name)
    shutil.copytree(TEMPLATE/'budget-overlay/hld-new',root/'budget-overlay/hld-new')
    for file in (root/'budget-overlay/hld-new').rglob('*'):
        if file.is_file():
            assert sha(file)==template['files'][file.relative_to(root).as_posix()]
    for name in ('python-runtime.tar.gz','pytorch-verifier-debs.tar','verifier-deps.tar.gz','hld-new.tar.gz'):
        (root/name).hardlink_to((TEMPLATE/name).resolve())
    (root/'venv').symlink_to((TEMPLATE/'venv').resolve(),target_is_directory=True)
    (root/'smoke').mkdir()
    smoke = read(TEMPLATE/'smoke/result.json')
    assert smoke['passed'] and smoke['matchedToolResult'] and smoke['endpoint']==ENDPOINT and smoke['model']=='deepseek-flash'
    write(root/'smoke/result.json',smoke)
    write(root/'algorithm-source-lock.json',dict(parent,arms={'hld-new':parent,'delta2':child}))
    make_child(root,parent,files,program,child)
    shutil.copytree(root/'budget-overlay/hld-new',root/'budget-overlay/delta2')
    patch(root/'budget-overlay/delta2/.runtime/hld-old.patch.yml',
          '        semanticPlannerEnabled: true',
          '        semanticPlannerEnabled: true\n        delta2Workflow: "/opt/kz/delta2-program.json"')
    for arm in ('hld-new','delta2'):
        patch(root/f'budget-overlay/{arm}/container-run.mjs',
              "env.HLD_CLI_CRITIC=bundle.arm==='hld-new'?'1':'0';",
              """delete env.DELTA2_WORKFLOW;
delete env.DELTA2_TASK_ID;
delete env.DELTA2_VALIDATION_ID;
if(bundle.workflowPin){
  env.DELTA2_TASK_ID=bundle.workflowPin.task;
  env.DELTA2_VALIDATION_ID=bundle.workflowPin.validation;
}
env.HLD_CLI_CRITIC=bundle.arm==='hld-new'?'1':'0';""")
    with (root/'agents.py').open('a') as f:
        f.write("""

class Delta2(Compact):
    source_arm='delta2'
    @staticmethod
    def name():return 'delta2-workflow'

class OfflineDelta2(OfflineCompact):
    source_arm='delta2'
    @staticmethod
    def name():return 'delta2-workflow-keyless'
""")
    patch(root/'host_agent.py', "        command=['exec','-T','-w',self.cwd]",
          f"""        payload['workflowPin']=dict(task=os.environ['PAIRED_TASK'],validation={validation_id!r})
        command=['exec','-T','-w',self.cwd]""")
    patch(root/'entry_probe.py',"  cmd=['exec','-T','-w',agent.cwd]",
          f"""  payload['workflowPin']=dict(task=os.environ['PAIRED_TASK'],validation={validation_id!r})
  cmd=['exec','-T','-w',agent.cwd]""")
    patch(root/'entry_harbor.py',"'agents:OfflineFrozenRecuris')","'agents:OfflineFrozenRecuris','agents:Delta2','agents:OfflineDelta2')")
    patch(root/'campaign.py',"'FrozenRecuris' if row['arm']=='recuris' else 'Compact'",
          "'Delta2' if row['arm']=='delta2' else 'Compact'")
    patch(root/'campaign.py','PORT=33954','PORT=33957')
    patch(root/'campaign.py','port=56452','port=56459')
    patch(root/'campaign.py','total_trials=2,retry_batches=0','total_trials=16,retry_batches=0')
    patch(root/'queue_policy.py',"ARMS=('hld-new','recuris')","ARMS=('hld-new','delta2')")
    # A failed unpaid preflight blocks its partner from paid admission.
    patch(root/'tb_capacity_policy.py'," waiting={r['task']",
          " failed={r['task'] for r in rows if r['state']=='engineering_failure' and not r.get('preflight_ok')}\n waiting={r['task']")
    patch(root/'tb_capacity_policy.py'," if (admitted/(r['task']+'.json')).is_file()",
          " if r['task'] not in failed and (admitted/(r['task']+'.json')).is_file()")
    patch(root/'campaign.py',"                held_disk=False",
          """                blocked={r['task'] for r in rows if r['state']=='engineering_failure' and not r.get('preflight_ok')}
                for row in rows:
                    if row['task'] in blocked and row['state']=='pending':
                        finish(row,dict(engineering_clean=False,reason='paired_preflight_failed',paid_calls=0))
                held_disk=False""")

    tasks = read(DATA/'tasks.json')
    assert tasks['commit']==read(TEMPLATE/'protocol.json')['commit']
    selected = {row['name']:row for row in tasks['tasks']}
    tasks['tasks'] = [selected[task] for task in TASKS]
    write(root/'tasks.json',tasks)
    dep = root/'dependencies'
    (dep/'official/tasks').mkdir(parents=True)
    old_dep = DATA/'dependencies'
    old_seal = read(old_dep/'ready.json')['files']
    paths = [name for name in old_seal if any(name.startswith(f'official/tasks/{t}/') for t in TASKS)]
    shutil.copy2(TEMPLATE/'dependencies/network_proxy.py',dep/'network_proxy.py')
    dep_seal={'network_proxy.py':read(TEMPLATE/'dependencies/ready.json')['files']['network_proxy.py']}
    dep_seal.update({name:old_seal[name] for name in paths})
    for directory in ('environment-locks','image-admissions','image-cache','dependency-cache'):
        (root/directory).mkdir()
    for task in TASKS:
        (dep/'official/tasks'/task).symlink_to((old_dep/'official/tasks'/task).resolve())
        assert any(n.startswith(f'official/tasks/{task}/') for n in paths)
        for directory in ('environment-locks','image-admissions'):
            shutil.copy2(DATA/directory/f'{task}.json',root/directory)
        for filename in ('ready.json','expected.json'):
            path = DATA/'image-cache'/task/filename
            if path.exists():
                folder = root/'image-cache'/task
                folder.mkdir(exist_ok=True)
                shutil.copy2(path,folder)
        info = read(root/'image-admissions'/f'{task}.json')
        image = selected[task]['environment']['docker_image']
        result = subprocess.run(['docker','image','inspect','--format','{{.Id}}',image],
                                capture_output=True,text=True,check=True,timeout=20)
        assert info['image']==image and result.stdout.strip()==info['image_id'], task
        cache = root/'dependency-cache'/task
        cache.mkdir()
        source = DATA/'dependency-cache'/task
        shutil.copy2(source/'ready.json',cache)
        (cache/'dependencies.tar').hardlink_to((source/'dependencies.tar').resolve())
    write(dep/'ready.json',dict(passed=True, files=dep_seal))
    old_disk = read(DATA/'disk-reservations.json')
    write(root/'disk-reservations.json',{task:old_disk[task] for task in TASKS})
    rows = [dict(task=task,arm=arm,stage='first',job=f'delta2-pair-{i+1:02d}-{arm}-{task}',state='pending')
            for i,task in enumerate(TASKS) for arm in (('hld-new','delta2') if i%2==0 else ('delta2','hld-new'))]
    write(root/'claimed-pending.json',dict(rows=rows))
    budget = read(TEMPLATE/'budget-profile.json')
    assert (budget['endpoint'],budget['model'],budget['task_limit_microcny'],budget['solver_seconds'],
            budget['requests_per_task'],budget['tools_per_task']) == (ENDPOINT,'deepseek-flash',50_000_000,7200,400,600)
    budget.update(campaign_limit_microcny=800_000_000,jobs=[row['job'] for row in rows])
    write(root/'budget-profile.json',budget)
    experiment = read(TEMPLATE/'experiment.json')
    experiment.update(task_count=8,trial_count=16,campaign_cny=800)
    write(root/'experiment.json',experiment)
    protocol = read(TEMPLATE/'protocol.json')
    protocol.update(selection=TASKS,arms=[parent['method'],child['method']],
                    source_by_arm={'hld-new':parent['method'],'delta2':child['method']},
                    source_trees={'hld-new':PARENT,'delta2':digest(canonical(sums,sort=True))},
                    candidate_source_tree=digest(canonical(sums,sort=True)),parent_source_tree=PARENT,
                    total_trials=16,max_trials_with_retry=16,experiment=experiment,
                    historical_exposure='Historical benchmark images only; excluded delta2 training and replay tasks.',
                    comparison='One new paid run per arm per held-out task; alternating arm order.',
                    workflow={'validationId':validation_id,'programId':PROGRAM,'engineSourceHash':ENGINE,'excluded':excluded})
    protocol['budget']['campaign_cny']=800
    write(root/'protocol.json',protocol)
    (root/'experiment.py').write_text(f"""import json
def validate_protocol(root):
    read=lambda n:json.loads((root/n).read_bytes())
    assert read('experiment.json')==read('protocol.json')['experiment']=={experiment!r}
    assert read('claimed-pending.json')['rows']=={rows!r}
    assert [row['name'] for row in read('tasks.json')['tasks']]=={list(TASKS)!r}
    assert read('budget-profile.json')['jobs']=={budget['jobs']!r}
""")
    shutil.copy2(payload/'tb2-pair-summary.py',root/'pair-summary.py')
    shutil.copy2(Path(__file__),root/'deployment.py')
    sealed = [*core,'experiment.py','experiment.json','protocol.json','tasks.json','algorithm-source-lock.json',
              'budget-profile.json','disk-reservations.json','claimed-pending.json','hld-new.tar.gz','delta2.tar.gz',
              'python-runtime.tar.gz','pytorch-verifier-debs.tar','verifier-deps.tar.gz']
    from relay_region import install
    install(root)
    import llm_identity
    llm_identity.install(root)
    sealed += [file.relative_to(root).as_posix() for file in (root/'budget-overlay').rglob('*') if file.is_file()]
    write(root/'ready.json',dict(passed=True,files={name:sha(root/name) for name in sealed}))
    subprocess.run([root/'venv/bin/python','-B',root/'campaign.py'],cwd=root,check=True,timeout=90)
    subprocess.run([root/'venv/bin/python','-B','-c',
                    "import agents; assert agents.Compact.arm == agents.Delta2.arm == 'hld-old'; "
                    "assert agents.Delta2.source_arm == agents.OfflineDelta2.source_arm == 'delta2'"],
                   cwd=root,check=True,timeout=25)
    write(root/'validation.json',dict(passed=True,validationId=validation_id,engineSourceHash=ENGINE,
                                      workflowId=PROGRAM,archives={arm:sha(root/f'{arm}.tar.gz') for arm in ('hld-new','delta2')}))
    root.rename(ROOT)
    print(ROOT,flush=True)


if __name__=='__main__':
    stage(Path(sys.argv[1]).resolve())
