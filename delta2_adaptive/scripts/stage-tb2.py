"""Prepare a fresh Harbor campaign from the frozen GPT transport on surf3.

stage does not contact an LLM or dispatch a solver. All arms install the same
source into a fresh trial container. The only per-arm input is the policy.
"""
import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile


TEMPLATE = Path('/mnt/data3/surf3/tb2-gpt62sol-delta-delta2-paired8-20261212')
BASE_ARCHIVE = '509a9403250caef81e71543a4da9f22d21d40ddb1babcb82adf8359a683bcc5c'
ROOT = Path(__file__).resolve().parents[1]
INDEPENDENT = {
    name: dict(version=4, stallThreshold=3, readRepeats=reads, failedChecks=checks)
    for name, reads, checks in (('read2', 2, 0), ('read3', 3, 0), ('check2', 0, 2))
}
HISTORY = {f'history{n}': dict(version=5, stallThreshold=3, historyRepeats=n) for n in (3,5)}


def read(path):
    return json.loads(path.read_bytes())


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2) + '\n', encoding='utf8')


def compact(value, *, sort=False):
    return json.dumps(value, sort_keys=sort, ensure_ascii=False, separators=(',', ':')).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def replace(path, old, new):
    source = path.read_text()
    require(source.count(old) == 1, 'Unexpected frozen entry in ' + path.name)
    path.write_text(source.replace(old, new), encoding='utf8')


def source_modules(project):
    modules = {p.name: p.read_bytes() for p in sorted((project / 'src').glob('*.mjs'))}
    require('review-timing.mjs' in modules and 'plugin.mjs' in modules, 'Missing timing source')
    return modules


def source_hashes(modules):
    values = {name: digest(data) for name, data in modules.items()}
    return values, digest(compact(list(values.items())))


def locked_record(study, filename, key):
    data = read(study / filename)
    ident = data.pop(key)
    require(ident == digest(compact(data)), 'Changed registered record: ' + filename)
    return data, ident


def plan(study, mode, source_hash):
    if mode == 'develop-no-monitor':
        spec, study_id = locked_record(study, 'paired-study.json', 'studyId')
        tasks = spec['tasks']
        require(spec['sourceHash'] == source_hash and tasks and len(tasks) == len(set(tasks))
                and all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in tasks)
                and set(tasks).isdisjoint(spec['heldout']), 'Invalid development roster')
        policies = {'fixed': {'version':2,'stallThreshold':3}}
        if spec.get('policyFamily') == 'history-v5':
            heldout = spec['heldout']
            require(isinstance(heldout,list) and len(heldout)==len(set(heldout))
                    and all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in heldout)
                    and set(heldout).isdisjoint(read(ROOT/'evolution/history-exposure.json'))
                    and set(heldout).isdisjoint(spec.get('excluded', []))
                    and set(heldout).isdisjoint(spec.get('previouslyExposed', [])),
                    'Invalid history held-out roster')
            policies.update(HISTORY)
        elif 'policyFamily' in spec:
            require(spec['policyFamily'] == 'independent-v4', 'Unregistered development policy family')
            policies.update(INDEPENDENT)
        else:
            policies.update({name: {'version':3,'stallThreshold':3,'blockedReviewAfter':n}
                             for name,n in (('early',4),('late',8))})
        return dict(mode=mode, tasks=tasks, validation=study_id, sourceHash=source_hash, policies=policies)
    if mode == 'evolved-no-monitor':
        spec, study_id = locked_record(study, 'paired-study.json', 'studyId')
        selection_file = study/'selection.json'
        selected = read(selection_file)
        tasks = spec['tasks']
        fixed = {'version': 2, 'stallThreshold': 3}
        require(spec['sourceHash'] == source_hash and spec['selectionSha256'] == sha(selection_file),
                'Solver source or frozen selection changed')
        require(selected.get('schema') in (2, 3, 4) and selected.get('decision') == 'promote',
                'Independent validation requires a candidate supported by the current development selection')
        require(tasks and len(set(tasks)) == len(tasks) and all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in tasks)
                and set(selected['developmentTasks']).issubset(spec['excluded'])
                and set(tasks).isdisjoint(spec['excluded']), 'Invalid development/held-out split')
        evolved = selected['selectedPolicy']
        if selected['schema'] in (3, 4):
            history = selected['schema'] == 4
            family, candidates = ('history-v5', HISTORY) if history else ('independent-v4', INDEPENDENT)
            require(selected.get('policyFamily') == spec.get('policyFamily', 'independent-v4') == family
                    and selected['selected'] in candidates and evolved == candidates[selected['selected']],
                    'Expected a single registered intervention')
            if history:
                require(spec['developmentStudy'] != selected['selectionId'] and selected.get('evidence')
                        and set(tasks).isdisjoint(read(ROOT/'evolution/history-exposure.json'))
                        and selected.get('baselinePolicy') == fixed, 'History selection requires whole-task evidence')
            if spec['developmentStudy'] == selected['selectionId']:
                modules = [(k[4:], v) for k, v in sorted(selected['sourceHashes'].items()) if k.startswith('src/')]
                require(modules and digest(compact(modules)) == source_hash, 'Fork selection source mismatch')
            else:
                require(selected.get('studyId') == spec['developmentStudy'] and selected.get('sourceHash') == source_hash
                        and selected.get('heldout') == tasks, 'Whole-task selection source or split mismatch')
        else:
            require('policyFamily' not in spec and evolved.get('version') == 3,
                    'Expected a version-3 validation policy')
        return dict(mode=mode, tasks=tasks, validation=study_id, sourceHash=source_hash,
                    policies={'fixed':fixed, 'evolved':evolved})
    if mode == 'monitor':
        spec, study_id = locked_record(study, 'monitor-study.json', 'studyId')
        tasks = spec['tasks']
        require(spec['sourceHash'] == source_hash and len(tasks) == len(set(tasks)) == 12
                and all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in tasks)
                and not set(tasks).intersection(spec['excluded']), 'Invalid Monitor ablation roster')
        fixed = {'version': 2, 'stallThreshold': 3}
        return dict(mode=mode, tasks=tasks, validation=study_id, sourceHash=source_hash,
                    policies={arm:fixed for arm in ('monitor-on','monitor-off')})
    spec, study_id = locked_record(study, 'study.json', 'studyId')
    require(source_hash == spec['sourceHash'], 'Source differs from registered study')
    policies = spec['policies']
    require(policies == {k: {'version': 2, 'stallThreshold': n}
                         for k, n in [('early', 2), ('fixed', 3), ('late', 5)]}, 'Unexpected policy protocol')
    if mode == 'heldout':
        selection, binding = locked_record(study, 'selection.json', 'selectionId')
        require(selection['studyId'] == study_id and read(study/'adaptive.json') == policies[selection['selected']],
                'Selected policy does not match registered study')
        policies = {'native': None, 'fixed': policies['fixed'], 'adaptive': policies[selection['selected']]}
        tasks = spec['heldout']
    else:
        binding, tasks = study_id, spec['development']
        if mode == 'diagnostic':
            policies = {'native': None, 'fixed': policies['fixed']}
    require(tasks and len(set(tasks)) == len(tasks) and all(re.fullmatch(r'[a-z0-9][a-z0-9-]*', t) for t in tasks),
            'Invalid task roster')
    return dict(mode=mode, tasks=tasks, policies=policies, validation=binding, sourceHash=source_hash)


def write_source_archive(root, modules, lock, helper):
    members = [('hld-old/src/' + name, data) for name, data in modules.items()]
    members.append(('hld-old/scripts/restore-checkpoint.mjs', helper))
    members.append(('kz/pilot-source-lock.json', compact(lock)))
    with tarfile.open(root/'adaptive-src.tar.gz', 'w:gz') as archive:
        for name, data in members:
            entry = tarfile.TarInfo(name)
            entry.size = len(data)
            entry.mode = 0o644
            archive.addfile(entry, io.BytesIO(data))


def patch_host(root, arms):
    runner = root/'budget-overlay/hld-new/container-run.mjs'
    replace(runner, 'delete env.DELTA2_WORKFLOW;', '''delete env.DELTA2_WORKFLOW;
env.https_proxy=env.HTTPS_PROXY;
env.http_proxy=env.HTTP_PROXY;
env.no_proxy=env.NO_PROXY;
delete env.DELTA_REVIEW_POLICY;
if (!bundle.workflowPin?.task || !bundle.workflowPin?.validation) throw Error('Missing timing binding');
if (bundle.workflowPin.file) env.DELTA_REVIEW_POLICY='/opt/kz/'+bundle.workflowPin.file;''')
    host = root/'host_agent.py'
    anchor = '        overrides = ROOT/'
    replacement = """        await env.upload_file(ROOT/'adaptive-src.tar.gz','/installed-agent/adaptive-src.tar.gz')
        installed=await self.exec_as_root(env,'mv /opt/hld-old/src /opt/hld-old/src-parent && tar -xzf /installed-agent/adaptive-src.tar.gz -C /opt',timeout_sec=60)
        if installed.return_code: raise RuntimeError('Could not install pinned timing source')
"""
    replace(host, anchor, replacement + anchor)
    old_pin = next(l for l in host.read_text().splitlines() if l.strip().startswith("payload['workflowPin']"))
    replace(host, old_pin, "        from timing_binding import trial_pin\n        payload['workflowPin']=trial_pin()")
    replace(host, "with sidecar(trial_network(env),'solver') as address:",
            "with sidecar(trial_network(env),'solver',egress_receipt=self.logs_dir/'model-egress.jsonl') as address:")
    sidecar = root/'surf3_sidecar.py'
    replace(sidecar, "def sidecar(network,purpose,socket_path=SOCKET):",
            "def sidecar(network,purpose,socket_path=SOCKET,egress_receipt=None):")
    replace(sidecar, "        output=docker('inspect',cid,check=False)", """        if egress_receipt:
            output=docker('logs',cid,check=False)
            records=[s.partition('MODEL_PEER ')[2] for s in output.stdout.splitlines() if s.startswith('MODEL_PEER ')]
            egress_receipt.write_text(''.join(s+'\\n' for s in records))
        output=docker('inspect',cid,check=False)""")
    replace(root/'model_proxy.py', '                stream.connect(address)', """                stream.connect(address)
                if host=='api-cn.relaycore.cn':
                    print('MODEL_PEER '+json.dumps(dict(time=time.time(),host=host,peer=stream.getpeername()[0])),flush=True)""")
    probe = root/'entry_probe.py'
    old = next(l for l in probe.read_text().splitlines() if "payload['workflowPin']" in l)
    replace(probe, old, "  from timing_binding import trial_pin\n  payload['workflowPin']=trial_pin()")
    body = probe.read_text()
    start = body.index("    if agent.source_arm=='delta2':")
    end = body.index("    assert ledger.status()", start)
    probe.write_text(body[:start] + """    pin=payload['workflowPin']
    events=await agent.exec_as_root(environment,"grep -h -F 'delta_review_policy_loaded' /logs/agent/live/kz/*.jsonl",timeout_sec=15)
    if events.return_code: raise RuntimeError('Timing plugin did not load')
    records=[json.loads(line) for line in events.stdout.splitlines()]
    if not records or not all(e.get('event')=='delta_review_policy_loaded' and e.get('policy')==pin['policy'] and e.get('taskId')==pin['task'] and e.get('validationId')==pin['validation'] and e.get('sourceHash')==pin['sourceHash'] for e in records):
     raise RuntimeError('Wrong installed task, validation, policy or source')
""" + body[end:], encoding='utf8')
    campaign = root/'campaign.py'
    replace(campaign, "{'hld-new':'Compact','delta2':'Delta2'}[row['arm']]", "'Compact'")
    replace(campaign, "PAIRED_TASK=row['task'],", "PAIRED_TASK=row['task'],TIMING_JOB=row['job'],")
    replace(campaign, "port=55934", "port=0")
    replace(campaign, "    precheck(resume);bundle=", "    precheck(resume)\n    from timing_ingress import attest\n    attest(ROOT)\n    bundle=")
    replace(root/'spending.py', 'self.server = server_for(self.ledger, self.token, host, port)',
            "self.server = server_for(self.ledger, self.token, host, port)\n        self.url = f'http://{host}:{self.server.server_port}'")
    replace(root/'queue_policy.py', "ARMS=('hld-new','delta2')", 'ARMS='+repr(tuple(arms)))
    (root/'timing_binding.py').write_text("""import json,os
from pathlib import Path
def trial_pin():
    root=Path(__file__).resolve().parent
    plan=json.loads((root/'timing-plan.json').read_bytes())
    [job]=[r for r in json.loads((root/'claimed-pending.json').read_bytes())['rows'] if r['job']==os.environ['TIMING_JOB']]
    if job['task']!=os.environ['PAIRED_TASK']: raise ValueError('Mismatched trial')
    policy=plan['policies'][job['arm']]
    return dict(task=job['task'],validation=plan['validation'],sourceHash=plan['sourceHash'],
                policy=policy,file=None if policy is None else 'review-'+job['arm']+'.json')
""", encoding='utf8')


def stage(template, project, study, mode, dest, check_only=False, task_cache=None):
    require(sys.platform == 'linux' and dest.resolve().parent == template.resolve().parent and dest != template
            and dest.name.startswith('tb2-') and not dest.exists(), 'Choose a fresh sibling tb2-* directory')
    modules = source_modules(project)
    hashes, source_hash = source_hashes(modules)
    config = plan(study, mode, source_hash)
    if mode == 'evolved-no-monitor':
        node = next((p for p in (study/'node',study.parent/'node') if p.is_file()), None) or shutil.which('node')
        require(node, 'A Node runtime is required to verify development evidence before staging')
        subprocess.run([node,project/'evolution/verify-promotion.mjs',study],check=True)
    tasks, arms = config['tasks'], list(config['policies'])
    proto, budget = read(template/'protocol.json'), read(template/'budget-profile.json')
    task_cache = task_cache or template
    old_tasks = read(task_cache/'tasks.json')
    require(old_tasks['commit'] == proto['commit'], 'Task cache belongs to a different benchmark revision')
    inventory = {task['name']: task for task in old_tasks['tasks']}
    require(set(tasks) <= inventory.keys(), 'A registered task has no frozen cache on this host template')
    require(proto['model'] == budget['model'] == 'gpt-6.2-sol' and proto['reasoning_effort'] == 'low' and
            proto['endpoint'] == budget['endpoint'] == 'https://api-cn.relaycore.cn/v1/responses' and
            [budget[k] for k in ('requests_per_task','tools_per_task','solver_seconds','task_limit_microcny')]
            == [400,600,7200,50_000_000] and proto['model_request_concurrency'] == 4, 'Frozen host protocol drift')
    seal = read(template/'ready.json')
    require(seal['passed'] and seal['files']['hld-new.tar.gz'] == BASE_ARCHIVE, 'Wrong frozen host')
    with tempfile.TemporaryDirectory(dir=dest.parent, prefix='.tb2-timing-stage-') as scratch:
        root = Path(scratch)/'campaign'
        root.mkdir(mode=0o700)
        for name, expected in seal['files'].items():
            rel = Path(name)
            src, to = template/rel, root/rel
            keep = (rel.suffix=='.py' and len(rel.parts)==1 and name!='experiment.py' or
                    rel.parts[:2]==('budget-overlay','hld-new') or name in
                    ('GPT-SMOKE.json','wire-verify.json','python-runtime.tar.gz','verifier-deps.tar.gz','hld-new.tar.gz'))
            if not keep:
                continue
            require(sha(src) == expected, 'Frozen file changed: '+name)
            to.parent.mkdir(parents=True, exist_ok=True)
            if name.endswith('.tar.gz'):
                os.link(src.resolve(),to)
            else:
                shutil.copy2(src,to)
        (root/'venv').symlink_to((template/'venv').resolve())
        # Only the existing read-only official task tree is shared. Mutable locks and job outputs are fresh.
        dep = root/'dependencies'
        (dep/'official/tasks').mkdir(parents=True)
        dep_lock = read(task_cache/'dependencies/ready.json')['files']
        dep_files = {'network_proxy.py': read(template/'dependencies/ready.json')['files']['network_proxy.py']}
        shutil.copy2(template/'dependencies/network_proxy.py',dep/'network_proxy.py')
        for task in tasks:
            prefix = f'official/tasks/{task}/'
            sealed = {k:v for k,v in dep_lock.items() if k.startswith(prefix)}
            require(sealed, 'Official task not sealed: '+task)
            dep_files.update(sealed)
            (dep/'official/tasks'/task).symlink_to((task_cache/'dependencies/official/tasks'/task).resolve(strict=True))
            for folder in ('environment-locks','image-admissions','image-cache','dependency-cache'):
                if folder.endswith(('locks','admissions')):
                    relative = Path(folder,task+'.json')
                else:
                    relative = Path(folder,task,'ready.json')
                (root/relative).parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(task_cache/relative,root/relative)
            cache = Path('dependency-cache',task)
            archive = (task_cache/cache/'dependencies.tar').resolve()
            require(sha(archive) == read(root/cache/'ready.json')['archive_sha256'], 'Changed verifier cache')
            os.link(archive,root/cache/'dependencies.tar')
            src = read(root/'image-admissions'/(task+'.json'))
            actual = subprocess.check_output(['docker','image','inspect','--format','{{.Id}}',src['image']],text=True).strip()
            require(actual==src['image_id'] and src['image']==inventory[task]['environment']['docker_image'],'Missing or changed task image')
        write(dep/'ready.json',dict(passed=True,files=dep_files))
        parent = read(template/'algorithm-source-lock.json')['arms']['hld-new']
        helper = (project/'scripts/restore-checkpoint.mjs').read_bytes()
        lock = dict(parent,method=read(project/'package.json')['name']+' '+source_hash[:12],
                    sources=hashes,checkpoint_helper_sha256=digest(helper))
        write_source_archive(root,modules,lock,helper)
        write(root/'algorithm-source-lock.json',{**lock,'arms':{'hld-new':lock}})
        base_patch = (root/'budget-overlay/hld-new/gpt-delta.patch.yml').read_text()
        require('delta2Workflow:' not in base_patch and 'semanticPlannerEnabled: true' in base_patch,'Expected unmodified native planner')
        for arm,policy in config['policies'].items():
            if policy is not None:
                write(root/'budget-overlay/hld-new'/('review-'+arm+'.json'),policy)
        patch_host(root,arms)
        if mode in ('monitor','evolved-no-monitor','develop-no-monitor'):
            from monitor_ablation import install
            install(root, project, fixed_monitor_off=(mode != 'monitor'))
        if mode in ('evolved-no-monitor','develop-no-monitor'):
            shutil.copy2(project/'scripts/overlap_capacity.py', root/'supplement_capacity.py')
        shutil.copy2(project/'scripts/timing_ingress.py',root/'timing_ingress.py')
        write(root/'timing-plan.json',config)
        suffix = digest(dest.name.encode())[:8]
        rows = [dict(task=t,arm=arm,stage='first',state='pending',job=f'timing-{suffix}-{i:02d}-{arm}-{t}')
                for i,t in enumerate(tasks) for arm in (arms[i%len(arms):]+arms[:i%len(arms)])]
        write(root/'claimed-pending.json',dict(rows=rows))
        write(root/'tasks.json',{**old_tasks,'tasks':[inventory[t] for t in tasks]})
        reserves=read(task_cache/'disk-reservations.json')
        write(root/'disk-reservations.json',{t:reserves[t] for t in tasks})
        experiment=dict(proto['experiment'],task_count=len(tasks),trial_count=len(rows),campaign_cny=50*len(rows))
        write(root/'experiment.json',experiment)
        budget.update(campaign_limit_microcny=50_000_000*len(rows),jobs=[r['job'] for r in rows])
        write(root/'budget-profile.json',budget)
        proto.pop('workflow',None)
        proto.update(selection=tasks,arms=arms,source_by_arm={a:lock['method'] for a in arms},
                     source_trees={a:digest(compact(hashes,sort=True)) for a in arms},
                     candidate_source_tree=digest(compact(hashes,sort=True)),total_trials=len(rows),max_trials_with_retry=len(rows),
                     experiment=experiment,timing=config,comparison='Matched semantic review timing',
                     prior_protocol=str(template/'protocol.json'),historical_exposure=mode+' roster from registered study')
        proto['budget']['campaign_cny']=50*len(rows)
        if mode == 'monitor':
            proto.update(comparison='Fresh whole-task paired LLM Monitor ablation under fixed v2 threshold 3',
                         historical_exposure='Excluded registered development, diagnostic, evolution and prior fork tasks',
                         treatment={'monitor-on':True,'monitor-off':False})
            shutil.copy2(study/'monitor-study.json',root/'monitor-study.json')
        if mode == 'evolved-no-monitor':
            proto.update(comparison='Fixed versus development-selected semantic review policy with LLM Monitor disabled',
                         treatment=config['policies'],monitorEnabled=False,
                         historical_exposure='Whole tasks outside the registered exposure and development sets')
            for name in ('paired-study.json','selection.json'):
                shutil.copy2(study/name,root/name)
        if mode == 'develop-no-monitor':
            proto.update(comparison='Prospective development of semantic review timing with LLM Monitor disabled',
                         treatment=config['policies'],monitorEnabled=False,historical_exposure='Development only')
            shutil.copy2(study/'paired-study.json',root/'paired-study.json')
        write(root/'protocol.json',proto)
        (root/'experiment.py').write_text('''import json
def validate_protocol(root):
    def read(name): return json.loads((root/name).read_bytes())
    plan=read('timing-plan.json'); rows=read('claimed-pending.json')['rows']
    expected={(task,arm) for task in plan['tasks'] for arm in plan['policies']}
    if len(rows)!=len(expected) or {(r['task'],r['arm']) for r in rows}!=expected:
        raise ValueError('Wrong registered pairs')
    if read('protocol.json')['timing']!=plan or read('budget-profile.json')['jobs']!=[r['job'] for r in rows]:
        raise ValueError('Experiment configuration does not match queue')
''', encoding='utf8')
        for script in root.glob('*.py'):
            compile(script.read_text(),script.name,'exec')
        write(root/'validation.json',dict(passed=True,stage='host configuration checked; native DSH runs in per-attempt keyless preflight',sourceHash=source_hash))
        files={p.relative_to(root).as_posix():sha(p) for p in root.rglob('*')
               if p.is_file() and p.name!='ready.json' and not p.name=='dependencies.tar'}
        files.update({str(Path('dependency-cache',t,'ready.json')):sha(root/'dependency-cache'/t/'ready.json') for t in tasks})
        files['dependencies/ready.json']=sha(dep/'ready.json')
        write(root/'ready.json',dict(passed=True,files=files))
        subprocess.run([root/'venv/bin/python','-B','-c','import campaign; campaign.validate()'],
                       cwd=root,check=True,timeout=180)
        if not check_only:
            require(not dest.exists(),'Destination already exists')
            root.rename(dest)
        return dict(staged=not check_only,sourceHash=source_hash,validation=config['validation'],tasks=tasks,arms=arms)


if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('study',type=Path)
    parser.add_argument('destination',type=Path)
    parser.add_argument('--template',type=Path,default=TEMPLATE)
    parser.add_argument('--task-cache',type=Path,help='Prior same-commit campaign with all selected task images and verifier archives')
    parser.add_argument('--project',type=Path,default=ROOT)
    parser.add_argument('--mode',choices=['diagnostic','development','heldout','monitor','evolved-no-monitor','develop-no-monitor'],default='diagnostic')
    parser.add_argument('--check-only',action='store_true',help='Build and verify in a private temporary directory, then discard it')
    args=parser.parse_args()
    print(json.dumps(stage(args.template.resolve(),args.project,args.study,args.mode,args.destination.resolve(),args.check_only,args.task_cache)))
