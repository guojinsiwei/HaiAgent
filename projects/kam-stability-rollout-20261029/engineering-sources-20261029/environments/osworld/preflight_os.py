"""Zero-inference five-role runtime plus real CPU OSWorld reset/action/grader check."""
import argparse
import hashlib
import io
import json
import math
import os
from pathlib import Path
import sys
import time
import traceback

ROOT=Path(__file__).resolve().parent
CAMPAIGN=ROOT.parent.parent
sys.path[:0]=[str(ROOT),str(CAMPAIGN),str(CAMPAIGN/'SUZ')]


def save(path,value):
    temp=path.with_suffix('.tmp');temp.write_text(json.dumps(value,indent=2),encoding='utf-8');temp.replace(path)


def image_valid(raw):
    from PIL import Image
    if not isinstance(raw,(bytes,bytearray)) or not raw:raise ValueError('Screenshot bytes missing')
    with Image.open(io.BytesIO(raw)) as image:
        size=image.size
        if min(size)<100:raise ValueError('Unexpected tiny desktop screenshot')
        image.verify()
    return {'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'size':size}


def cpu_receipt(env):
    container=env.provider.container;container.reload();host=container.attrs.get('HostConfig',{})
    devices=host.get('Devices') or []
    if host.get('DeviceRequests') or host.get('Runtime')=='nvidia' or any(
        'nvidia' in str(d).lower() or '/dev/dri' in str(d).lower() for d in devices):
        raise RuntimeError('GPU access is forbidden')
    return {'container_id':container.id,'runtime':host.get('Runtime'),'nano_cpus':host.get('NanoCpus'),
        'memory_bytes':host.get('Memory'),'gpu_device_requests':[],'cpu_only':True}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--task-id',action='append',default=[])
    args=parser.parse_args()
    from common import deployment_hash,config
    from python.gui_sync import ObservationGate
    from runtime_preflight import verify_runtime
    from environment import make_environment
    from grading_cache import prepare_cache,archive_cache
    from cache_assets import prefetch
    stamp=str(time.time_ns());out=CAMPAIGN/'preflights/osworld'/stamp;out.mkdir(parents=True,exist_ok=False)
    deployment=deployment_hash()
    receipt={'passed':False,'model_calls':0,'cpu_only':True,'deployment_sha256':deployment,
        'started':time.time(),'output':str(out),'checks':[]}
    gate=ROOT/'runtime-ready.json'
    if gate.exists():(out/'prior-runtime-ready.json').write_bytes(gate.read_bytes())
    save(gate,receipt)
    try:
        os.environ['PATH']=str(ROOT/'.venv/bin')+os.pathsep+os.environ.get('PATH','')
        runtime_out=out/'runtime'
        runtime=verify_runtime(runtime_out,suz_root=CAMPAIGN/'SUZ',source_lock=CAMPAIGN/'source-lock.json')
        runtime=runtime if isinstance(runtime,dict) else json.loads((runtime_out/'runtime-preflight.json').read_text())
        if runtime.get('passed') is not True or runtime.get('model_calls')!=0:
            raise RuntimeError('Five-role runtime verification failed or used inference')
        receipt['runtime']=runtime
        rows=json.loads((ROOT/'task-manifest.json').read_text())['tasks']
        chosen=args.task_id or [rows[0]['id']]
        if len(set(chosen))!=len(chosen):raise ValueError('Duplicate preflight task ID')
        lookup={r['id']:r for r in rows}
        if any(tid not in lookup for tid in chosen):raise ValueError('Preflight task must belong to the frozen cohort')
        for index,tid in enumerate(chosen):
            env=None;check={'task':tid,'passed':False,'started':time.time(),'gui_actions':[]}
            taskout=out/(str(index)+'-'+tid);taskout.mkdir()
            try:
                row=lookup[tid];taskpath=ROOT/row['path']
                if hashlib.sha256(taskpath.read_bytes()).hexdigest()!=row['sha256']:raise RuntimeError('Task hash changed')
                task=json.loads(taskpath.read_text());prefetch(task)
                cache=prepare_cache(ROOT/'assets',taskout/'evaluation-cache',tid)
                env=make_environment(cache)
                obs=env.reset(task_config=task);check['cpu']=cpu_receipt(env)
                sync=ObservationGate(config(tid,'suz'),taskout)
                obs=sync.observe(env,obs,phase='initial')
                check['initial_screenshot']=image_valid(obs['screenshot']);(taskout/'initial.png').write_bytes(obs['screenshot'])
                actions=["pyautogui.moveTo(100,100)","pyautogui.press('shift')","pyautogui.moveTo(150,150)"]
                for step,action in enumerate(actions):
                    obs,*_=sync.step(env,action,obs)
                    shot=image_valid(obs['screenshot']);(taskout/f'action-{step+1}.png').write_bytes(obs['screenshot'])
                    check['gui_actions'].append({'action':action,'screenshot':shot})
                score=env.evaluate()
                if isinstance(score,bool) or not isinstance(score,(int,float)) or not math.isfinite(score) or not 0<=score<=1:
                    raise ValueError('Official evaluator returned invalid score')
                check.update(passed=True,official_score=score,grading_calls=1)
                archive_cache(cache,taskout/'grading-artifacts.json')
            except Exception as exc:
                traceback.print_exc();check['error']=type(exc).__name__+': '+str(exc)[:900]
            finally:
                if env:
                    try:env.close()
                    except Exception as exc:check.update(passed=False,cleanup_error=type(exc).__name__+': '+str(exc)[:400])
                check['finished']=time.time();receipt['checks'].append(check)
                save(taskout/'check.json',check);save(out/'receipt.json',receipt)
                print(json.dumps(check),flush=True)
            if not check['passed']:raise RuntimeError('Real OSWorld environment/grading preflight failed')
        if deployment_hash()!=deployment:raise RuntimeError('Deployment changed during preflight')
        receipt.update(passed=True,finished=time.time())
    except Exception as exc:
        receipt.update(passed=False,error=type(exc).__name__+': '+str(exc)[:900],finished=time.time())
    save(out/'receipt.json',receipt);save(gate,receipt)
    print(json.dumps({'passed':receipt['passed'],'receipt':str(out/'receipt.json'),'model_calls':0}),flush=True)
    return 0 if receipt['passed'] else 1


if __name__=='__main__':raise SystemExit(main())
