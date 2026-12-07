"""One queue item, with isolated model service and preserved environment output."""
import argparse,importlib.util,json,os,subprocess,sys,time
from pathlib import Path
R=Path(__file__).resolve().parent;C=R.parent;B=C.parent/'opencua-baseline-516-20261026'
def load(path):
    spec=importlib.util.spec_from_file_location('isolated_launch',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def main():
    p=argparse.ArgumentParser();p.add_argument('--job',type=int,required=True);p.add_argument('--preflight',action='store_true');a=p.parse_args()
    from release_gate import verify
    verify()
    job=json.loads((R/'jobs.json').read_text())[a.job];bench,arm,task=job['benchmark'],job['arm'],job['task']
    root=R/'environments'/bench/arm
    rows=json.loads((root/'task-manifest.json').read_text())['tasks'];index=next(i for i,x in enumerate(rows) if x['id']==task)
    path=root/rows[index]['path']
    output=(root/'preflights'/task if a.preflight else root/'runs'/arm/task)
    if bench=='androidworld':output=root/('preflight' if a.preflight else 'runs')/bench/arm/task
    if bench=='osworld' and a.preflight:output=root/'preflights'/task
    if output.exists():raise RuntimeError('Existing attempt preserved: '+str(output))
    logpath=R/'logs'/f'{a.job:03d}-{int(a.preflight)}-service.log';logpath.parent.mkdir(exist_ok=True)
    service=None
    try:
        if bench=='osworld' and a.preflight:
            sys.path.insert(0,str(root))
            from environment import make_environment
            from cache_assets import prefetch
            from grading_cache import prepare_cache
            from adapters.runtime_preflight import verify_runtime
            output.mkdir(parents=True);verify_runtime(output)
            spec=json.loads(path.read_text());prefetch(spec)
            cache=prepare_cache(root/'assets',output/'cache',task);env=make_environment(cache)
            try:
                obs=env.reset(task_config=spec);assert obs['screenshot']
                for _ in range(3):
                    obs,_,_,_=env.step('pyautogui.moveTo(1, 1)',pause=1);assert obs['screenshot']
                score=env.evaluate();assert isinstance(score,(float,int)) and 0<=score<=1
                result=dict(passed=True,model_calls=0,actions=3,official_grader_worked=True)
                (output/'result.json').write_text(json.dumps(result))
            finally:env.close()
        else:
            log=logpath.open('w')
            service=subprocess.Popen([str(C/'.venv/bin/python'),'-u',str(R/'method_service.py'),
                '--output',str(output),'--config',str(root/'model-config.json'),
                '--bucket',job['budget_bucket'],'--task',task],cwd=R,stdout=log,stderr=log)
            if bench=='osworld':
                proc=subprocess.run([str(root/'.venv/bin/python'),'-u',str(root/'worker.py'),
                    '--index',str(index),'--mode',arm],cwd=root,timeout=11000)
                result=json.loads((output/'worker-status.json').read_text())
                if result.get('stage')!='completed':raise RuntimeError(str(result.get('error',result.get('stage'))))
            elif bench=='webarena_verified':
                module=load(root/'launch.py');result=module.trial(path,preflight=a.preflight)
                if result.get('stage')!=('preflight_passed' if a.preflight else 'completed'):raise RuntimeError(result.get('error','Web trial failed'))
            else:
                module=load(root/'launch.py');result=module.trial('androidworld',path,arm,a.preflight)
                if result.get('status')!=('preflight_passed' if a.preflight else 'completed'):raise RuntimeError(result.get('error','Android trial failed'))
        if a.preflight:
            gate=dict(passed=True,benchmark=bench,model_calls=0,example_task=task,receipt=str(output),time=time.time())
            if bench=='androidworld':
                # Same harness and runtime across arms, each has its own fingerprint.
                for item in ['vlaa_gui','asm','agent_s1_fixed']:
                    dest=R/'environments'/bench/item;module=load(dest/'launch.py')
                    (dest/'ready-androidworld.json').write_text(json.dumps({**gate,'fingerprint':module.fingerprint(bench)}))
            (R/'gates').mkdir(exist_ok=True);(R/'gates'/(bench+'.json')).write_text(json.dumps(gate,indent=2))
        else:
            saved=json.loads((output/'result.json').read_text())
            if saved.get('error') or saved.get('official_score') is None:
                raise RuntimeError('Engineering result retained: '+str(saved.get('error') or saved.get('grading_error')))
        print(json.dumps(dict(job=a.job,preflight=a.preflight,completed=True,output=str(output))))
    finally:
        if service and service.poll() is None:
            service.terminate()
            try:service.wait(timeout=20)
            except subprocess.TimeoutExpired:service.kill();service.wait()

if __name__=='__main__':main()
