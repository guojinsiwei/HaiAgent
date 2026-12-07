"""Stage a serial, fresh OSWorld graph diagnostic using the proven batch pipeline."""
from pathlib import Path
import hashlib
import json
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent
BASE = Path('/data/share/lizh639/jz-live-validation-20261104')
SOURCE = BASE / 'fast-batch-20261105'
CURRENT = BASE / 'miniwob-restart-20261106'
OSWORLD = Path('/data/share/lizh639/gui-seed-selection-20261030/environments/osworld/yz')


def read(path):
    return json.loads(path.read_bytes())


def save(path, value):
    with path.open('x', encoding='utf-8') as file:
        json.dump(value, file, indent=2, ensure_ascii=False)


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'legacy launcher layout changed: {old}')
    return text.replace(old, new, 1)


def main():
    if ROOT != BASE/'osworld-graph-diagnostic-20261106' or (ROOT/'preflight.json').exists():
        raise ValueError('diagnostic destination must be fresh')
    plan=read(CURRENT/'plan.json')
    node=plan['node']
    runtime=ROOT/'runtime-r2'
    shutil.copytree(CURRENT/'runtime',runtime,ignore=shutil.ignore_patterns('__pycache__'))
    lock=json.loads(subprocess.check_output([node,str(runtime/'cli.mjs'),'lock'],text=True))
    if lock['sha256']!=plan['runtime_sha256']:
        raise ValueError('diagnostic runtime does not match current MiniWoB runtime')
    save(ROOT/'source-lock-r2.json',lock)
    for name in ('batch_recovery.py','evaluation_plan.py','evaluate_batch_r2.mjs',
                 'audit_suite_r2.py','baseline_sampling.py','sampling_selection.py'):
        shutil.copyfile(SOURCE/name,ROOT/name)
    manifest=read(SOURCE/'manifest.json')
    manifest.update(status='prepared',date='2026-11-06',experiment='serial OSWorld Graph diagnostic')
    if sum(t['split']=='train' for t in manifest['tasks'])!=8 or sum(t['split']=='validation' for t in manifest['tasks'])!=4:
        raise ValueError('unexpected task split')
    if len({t['id'] for t in manifest['tasks']})!=12:
        raise ValueError('train and validation overlap')
    for row in manifest['tasks']:
        task=OSWORLD/'OSWorld/evaluation_examples/examples'/row['domain']/(row['id']+'.json')
        raw=task.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row['task_sha256'] or json.loads(raw)['instruction']!=row['instruction']:
            raise ValueError('pinned OSWorld task changed')
    save(ROOT/'manifest.json',manifest)
    profile=read(SOURCE/'low-effort-profile.json')
    profile['runtime_overrides'].update(max_steps=20,max_requests=80,max_seconds=900)
    save(ROOT/'low-effort-profile.json',profile)
    text=(SOURCE/'run_batch_r2.py').read_text()
    edits=[
        ("assert str(R)=='/data/share/lizh639/jz-live-validation-20261104/fast-batch-20261105'",
         f"assert R==Path({str(ROOT)!r})\n    assert not resume,'fresh diagnostic only'"),
        ("        assert all((R/('train-'+str(i))/'batch-source.json').is_file() for i in range(1,9))\n",""),
        ("        if not plan['runtime_changed']:", "        if not plan['workflow_changed']:"),
        ("state['status']='finished_no_runtime_change';return", "state['status']='finished_no_graph_candidate';return"),
        ("if result.get('error') and result.get('model_requests',0)==0:",
         "if result.get('outcome_kind')=='engineering_failure' or (result.get('error') and result.get('model_requests',0)==0):"),
        ("+result['error']", "+str(result.get('error') or result.get('agent_status'))"),
        ("if (R/'USER-STOP.json').exists():raise RuntimeError('user stop')",
         "if any((R/name).exists() for name in ('USER-STOP.json','STOP-REQUEST.json','ERROR-STOP.json')):raise RuntimeError('user stop')"),
    ]
    for old,new in edits:
        text=replace_once(text,old,new)
    compile(text,str(ROOT/'run_diagnostic.py'),'exec')
    (ROOT/'run_diagnostic.py').write_text(text,encoding='utf-8')
    subprocess.run([node,'--check',str(ROOT/'evaluate_batch_r2.mjs')],check=True)
    save(ROOT/'preflight.json',{'status':'ready_for_budget','runtime_sha256':lock['sha256'],
        'training':8,'independent_validation_tasks':4,'episode_concurrency':1,
        'training_results_reused':False,'graph_only_evaluation':True,'max_gui_episodes':21,
        'api_calls':0,'gui_actions':0,'separate_ledger':str(ROOT/'budget.sqlite')})
    print((ROOT/'preflight.json').read_text())


if __name__=='__main__':
    main()
