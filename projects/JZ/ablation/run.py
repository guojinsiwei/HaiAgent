"""Paired frozen evaluation; explicit execution and one shared hard budget required."""
import argparse, hashlib, json, subprocess, sys
from pathlib import Path

def read(p): return json.loads(Path(p).read_text(encoding='utf-8-sig'))

def plan_jobs(configs, manifest, training):
    tasks=[t for t in manifest['tasks'] if t['split']=='validation']
    if not tasks or len({t['id'] for t in tasks})!=len(tasks):raise ValueError('Distinct held-out tasks required')
    if any(t['id'] in training for t in tasks):raise ValueError('Training task leaked into evaluation')
    arms=configs['arms'];jobs=[]
    for i,t in enumerate(tasks):
        # Rotate order to spread time/provider effects; each task gets all arms.
        for arm in arms[i%len(arms):]+arms[:i%len(arms)]:jobs.append((t,arm))
    return jobs

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--configs',required=True);p.add_argument('--manifest',required=True)
    p.add_argument('--training-tasks',required=True,help='JSON task ID list, or candidate with training_tasks')
    p.add_argument('--examples',required=True,help='OSWorld evaluation_examples/examples')
    p.add_argument('--output',required=True);p.add_argument('--vm-path');p.add_argument('--node',default='node')
    p.add_argument('--execute',action='store_true');p.add_argument('--budget-cny',type=float)
    a=p.parse_args();root=Path(__file__).resolve().parents[1];cfgdir=Path(a.configs).resolve()
    plan=read(cfgdir/'plan.json');training=read(a.training_tasks)
    if isinstance(training,dict):training=training['training_tasks']
    if not isinstance(training,list) or not all(isinstance(t,str) for t in training):raise ValueError('Explicit training task list required')
    jobs=plan_jobs(plan,read(a.manifest),set(training))
    prepared=[]
    for row,arm in jobs:
        task=Path(a.examples)/row['domain']/(row['id']+'.json');raw=task.read_bytes()
        if hashlib.sha256(raw).hexdigest()!=row['task_sha256']:raise ValueError('Benchmark input changed')
        cfg=read(cfgdir/(arm+'.json'))
        if cfg['collaboration_learning']['enabled'] or cfg.get('collaboration_registry'):raise ValueError('Heldout learning forbidden')
        if cfg['collaboration_source_sha256']!=plan['runtime_sha256']:raise ValueError('Config source mismatch')
        prepared.append((row,arm,task,cfg))
    actual=json.loads(subprocess.check_output([a.node,str(root/'cli.mjs'),'lock'],text=True))['sha256']
    if actual!=plan['runtime_sha256']:raise ValueError('Source changed; prepare again')
    if not a.execute:
        print(json.dumps({'status':'dry_run','episodes':len(prepared),'plan':plan}));return
    if not a.vm_path or a.budget_cny is None or not 0<a.budget_cny<1e6:p.error('Explicit finite budget and vm-path required')
    out=Path(a.output).resolve();out.mkdir(parents=True,exist_ok=False)
    (out/'experiment.json').write_text(json.dumps({'plan':plan,'training_tasks':training,'budget_cny':a.budget_cny,'tasks':sorted({row['id'] for row,_,_,_ in prepared})},indent=2))
    for row,arm,task,cfg in prepared:
        if (out/'USER-STOP.json').exists():break
        folder=out/row['id']/arm;folder.parent.mkdir(exist_ok=True)
        cfg.update(allow_live=True,monetary_limits_disabled=False,
            budget_cny=min(cfg.get('budget_cny',a.budget_cny),a.budget_cny),
            shared_budget={'path':str(out/'budget.sqlite'),'bucket':'ablation','total_limit_cny':a.budget_cny,'bucket_limit_cny':a.budget_cny})
        file=folder.parent/(arm+'.json');file.write_text(json.dumps(cfg,indent=2),encoding='utf-8')
        with (folder.parent/(arm+'.log')).open('w',encoding='utf-8') as log:
            r=subprocess.run([sys.executable,'-m','python.run_osworld','--config',str(file),'--task',str(task.resolve()),
                '--run-dir',str(folder),'--vm-path',a.vm_path,'--node',a.node],cwd=root/'yz_source',stdout=log,stderr=subprocess.STDOUT)
        result=read(folder/'result.json') if (folder/'result.json').exists() else {}
        if r.returncode or result.get('error') or result.get('outcome_kind')=='resource_limit':
            (out/'STOPPED.json').write_text(json.dumps({'task':row['id'],'arm':arm,'returncode':r.returncode,'result':result},indent=2));break

if __name__=='__main__':main()
