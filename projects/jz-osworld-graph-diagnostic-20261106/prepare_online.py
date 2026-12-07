"""Prepare the fresh 100-task OSWorld streams. No model or GUI work occurs here."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from urllib.parse import urlparse


ROOT=Path(__file__).resolve().parent
BASE=Path('/data/share/lizh639/jz-live-validation-20261104')
ACTIVE=BASE/'miniwob-restart-20261106'
ENV=Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')
ARMS=('full','without_local','without_task','without_collaboration')
QUOTAS={'chrome':14,'os':14,'vlc':10,'vs_code':10,'gimp':12,
        'libreoffice_calc':16,'libreoffice_impress':14,'libreoffice_writer':10}


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open('x',encoding='utf-8') as file:
        json.dump(value,file,indent=2,ensure_ascii=False)


def pin(value):
    raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,indent=2)+'\n').encode()
    return hashlib.sha256(raw).hexdigest()


def task_pool(domain, vm):
    rows=[]
    for path in (ENV/'OSWorld/evaluation_examples/examples'/domain).glob('*.json'):
        raw=path.read_bytes()
        task=json.loads(raw)
        if path.stem!=task.get('id') or not task.get('instruction') or not task.get('evaluator'):
            continue
        setup=task.get('config',[])
        if any(x['type'] in {'login','googledrive','update_browse_history','command'} for x in setup):
            continue
        assets=[item['url'] for step in setup if step['type']=='download'
                for item in step['parameters'].get('files',[])]
        if any(urlparse(url).scheme!='https' or urlparse(url).netloc!='huggingface.co' for url in assets):
            continue
        row={'id':task['id'],'domain':domain,'task_sha256':hashlib.sha256(raw).hexdigest(),
             'task_file':str(ROOT/'tasks'/path.name),'path_to_vm':str(vm),'asset_count':len(assets)}
        rows.append((row,raw))
    # Seeded ordering independent of historic scores and runtime feedback.
    return sorted(rows,key=lambda pair:hashlib.sha256(('jz-osworld-100-v1/'+pair[0]['id']).encode()).hexdigest())


def interleave(groups):
    return [rows[i] for i in range(max(map(len,groups))) for rows in groups if i<len(rows)]


def build_manifest(vm):
    training=[];local=[];validation=[]
    for domain,n in QUOTAS.items():
        rows=task_pool(domain,vm)
        if len(rows)<n+2:
            raise ValueError(f'insufficient {domain} tasks')
        groups=(rows[:n],rows[n:n+1],rows[n+1:n+2])
        for group,split in zip(groups,('train','development','validation')):
            for row,raw in group:
                row['split']=split
                with Path(row['task_file']).open('xb') as file:
                    file.write(raw)
        training.append([row for row,_ in groups[0]])
        local.append(groups[1][0][0])
        validation.append(groups[2][0][0])
    tasks=interleave(training)
    if len(tasks)!=100 or len({t['id'] for t in tasks+local+validation})!=116:
        raise ValueError('task split count or isolation check failed')
    checkpoints=[]
    for i,end in enumerate(range(8,100,8)):
        pick=lambda pool:[pool[(i*3+j)%len(pool)] for j in range(3)]
        checkpoints.append({'after_episode':end,'local_sources':pick(local),'task_validation':pick(validation)})
    return {'schema_version':1,'benchmark':'OSWorld installed task snapshot','tasks':tasks,'checkpoints':checkpoints,
            'per_arm':100,'batch_size':8,'arms':list(ARMS),'evolution_plan':{'min_distinct_training_tasks':8,'min_domains':3},
            'local_development_pool':local,'task_validation_pool':validation,'selection':'seeded by task ID and fixed domain quotas'}


def replace_once(text, old, new):
    if text.count(old)!=1:
        raise ValueError('native adapter integration point changed: '+old)
    return text.replace(old,new,1)


def main():
    if ROOT!=BASE/'osworld-online-100-20261106' or (ROOT/'preflight.json').exists():
        raise ValueError('prepare only in fresh authorized directory')
    original=read(ACTIVE/'plan.json')
    runtime=ROOT/'runtime'
    shutil.copytree(ACTIVE/'runtime',runtime,ignore=shutil.ignore_patterns('__pycache__'))
    node=original['node']
    def cli(*args):
        return json.loads(subprocess.check_output([node,str(runtime/'cli.mjs'),*args],text=True))
    if cli('lock')['sha256']!=original['runtime_sha256']:
        raise ValueError('upstream runtime pin changed')
    entry=runtime/'ablation/online/run.py'
    shutil.copyfile(ROOT/'osworld_episode.py',entry.with_name('osworld_episode.py'))
    text=entry.read_text()
    text=replace_once(text,"    if cfg.get('allow_live') is not True:raise ValueError('live episode disabled')",
        "    if cfg.get('allow_live') is not True:raise ValueError('live episode disabled')\n"
        "    if 'task_file' in job:\n        from osworld_episode import run_episode\n"
        "        return run_episode(cfg,job,out,node)")
    text=replace_once(text,"        taskfile=work/f'validation-{i}.json';save(taskfile,{'id':job['id'],'instruction':''})",
        "        from osworld_episode import environment,task_spec\n"
        "        taskfile=work/f'validation-{i}.json';save(taskfile,task_spec(job))")
    text=replace_once(text,"'adapter':'miniwob'","'adapter':'osworld'")
    text=replace_once(text,"'environment':{'task_name':job['name'],'seed':job['seed']}",
        "'environment':environment(job,work/f'validation-cache-{i}')")
    compile(text,str(entry),'exec')
    entry.write_text(text,encoding='utf-8')
    vm=ENV/'vm/Ubuntu.qcow2'
    if not vm.is_file() or not (ENV/'OSWorld/desktop_env').is_dir():
        raise ValueError('OSWorld runtime unavailable')
    subprocess.run(['docker','image','inspect','happysixd/osworld-docker','--format','{{.Id}}'],check=True)
    (ROOT/'tasks').mkdir()
    manifest=build_manifest(vm)
    save(ROOT/'manifest.json',manifest)
    config=read(BASE/'task-1/config.json')
    for key in ('api_key','provider_key_file','collaboration_evolution','collaboration_registry','collaboration_learning'):
        config.pop(key,None)
    config.update(allow_live=False,api_key_env='SUZ_API_KEY',benchmark='osworld',
                  mode='suz',structured_context=True,monetary_limits_disabled=False)
    save(ROOT/'base-config.json',config)
    lock=cli('lock')
    plan={k:original[k] for k in ('python','node','assets','osworld')}
    plan.update(runtime=str(runtime),runtime_sha256=lock['sha256'],base_config_sha256=pin(config),
                manifest_sha256=pin(manifest),episode_workers_per_arm=1)
    save(ROOT/'plan.json',plan)
    for arm in ARMS:
        d=ROOT/'arms'/arm;d.mkdir(parents=True)
        cli('init','--registry',str(d/'registry'),'--main-workflow','yes')
        save(d/'initial.json',cli('runtime-config','--registry',str(d/'registry'),'--mode','enforce'))
    for kind in ('transport','controller'):
        d=ROOT/'control'/kind;d.mkdir(parents=True)
        save(d/'settings.json',{'max_inflight':4})
        save(d/'health.json',{'consecutive_failures':0,'retry_at':0})
        for i in range(4):
            (d/f'slot-{i}.lock').touch()
    save(ROOT/'preflight.json',{'status':'ready_for_budget','training_tasks':100,'scored_executions':400,
        'local_development_tasks':8,'independent_task_validation':8,'episode_concurrency':4,
        'episode_workers_per_arm':1,'learning_every':8,'runtime_sha256':lock['sha256'],
        'assets_required_tasks':sum(t['asset_count']>0 for t in manifest['tasks']),
        'api_calls':0,'gui_actions':0})
    print((ROOT/'preflight.json').read_text())


if __name__=='__main__':
    main()
