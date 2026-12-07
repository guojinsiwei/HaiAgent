"""Injected-environment episode runner. Importing this module never starts a VM."""
import copy
import json
from pathlib import Path
import time

from .agent import MinimalGUIAgent, ResourceLimit, UserStopped, ProtocolFailure
from .manifest import check_task, task_record


def run_episode(config, client, env, task, directory, *, version=None, stop_requested=lambda:False):
    check_task(config, task)
    if task.get('split') not in ('train','development','validation','heldout'):
        raise ValueError('explicit task split required')
    if type(getattr(env,'live',None)) is not bool:
        raise ValueError('environment must declare live=True or live=False')
    if env.live and config.get('allow_live') is not True:
        raise ValueError('live GUI disabled')
    if config.get('allow_live') and (not env.live or getattr(client, 'live', None) is not True):
        raise ValueError('live episode requires both live model and live environment')
    if stop_requested():
        raise RuntimeError('user_stop')
    out=Path(directory)
    out.mkdir(parents=True,exist_ok=False)
    (out/'config.json').write_text(json.dumps(config,indent=2),encoding='utf-8')
    agent=MinimalGUIAgent(config,client,version=version,stop_requested=stop_requested)
    result={'task_id':task['task_id'],'arm':config['arm'],'split':task['split'],
            'official_score':None,'status':'running','error':None,'actions':0}
    started=time.monotonic()
    try:
        # Benchmark setup/grader fields remain on this side of the agent boundary.
        observation=env.reset(task_config=copy.deepcopy(task.get('environment_task',task)))
        agent.reset()
        for step in range(config['limits']['max_steps']):
            if stop_requested():
                result['status']='paused';break
            before=observation['screenshot']
            (out/f'frame-{step:03d}.png').write_bytes(before)
            try:
                action=agent.next_action(task['instruction'],before)
            except ProtocolFailure as error:
                result.update(status='model_protocol_failure', error=str(error))
                break
            if stop_requested():
                result['status']='paused';break
            if action['type'] in ('done','fail'):
                if hasattr(env,'finish'):env.finish(action)
                else:env.step(action['type'].upper(),pause=0)
                result['status']='agent_'+action['type'];break
            codes=action.get('codes',['WAIT'])
            done=False
            for code in codes:
                if stop_requested():
                    result['status']='paused';break
                if time.monotonic()-agent.started >= config['limits']['max_seconds']:
                    raise ResourceLimit('time_limit')
                observation,_reward,done,_info=env.step(code,pause=0.5)
                result['actions']+=1
                if done:break
            if result['status']=='paused':break
            agent.observe_result(before,action,observation['screenshot'])
            if done:
                result['status']='environment_done';break
        else:result['status']='step_limit'
        # No learning during heldout evaluation, and no score in agent trajectories.
        if stop_requested():result['status']='paused'
        if result['status']!='paused':
            result['official_score']=env.evaluate()
    except UserStopped:
        result['status']='paused'
    except ResourceLimit as error:
        result.update(status='paused' if stop_requested() else 'resource_limit',error=str(error))
        try:
            if result['status']!='paused':result['official_score']=env.evaluate()
        except Exception as grading_error:
            result.update(status='engineering_failure',error=str(grading_error)[:500])
    except Exception as error:
        result.update(status='engineering_failure',error=type(error).__name__+': '+str(error)[:500])
    finally:
        trajectory=agent.trajectory(task['task_id'],task['instruction'],task['split'],
                                    result['status'] not in ('engineering_failure','paused'))
        if task['split'] == 'train' and trajectory['completed']:
            trajectory['official_score'] = result['official_score']
            trajectory['outcome_status'] = result['status']
            trajectory['task_sha256'] = task_record(task)['task_sha256']
        (out/'trajectory.json').write_text(json.dumps(trajectory,indent=2),encoding='utf-8')
        result.update(requests=agent.requests,actual_requests=getattr(client,'actual_requests',agent.requests),
                      cost=getattr(client,'cost',None),seconds=time.monotonic()-started,version_id=agent.version['version_id'])
        (out/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    return result


class OSWorldEnvironment:
    """Caller-owned CPU environment, checked against Docker inspect evidence.

    Provisioning stays outside this package. Pass fresh inspect output for the
    container backing this desktop; no device request or GPU mapping is allowed.
    """
    live=True
    def __init__(self, desktop, *, container_inspect):
        host=container_inspect.get('HostConfig',{})
        if host.get('Runtime')!='runc' or host.get('DeviceRequests'):
            raise ValueError('OSWorld requires runc and zero device requests')
        devices=host.get('Devices',[])
        if not isinstance(devices,list) or any(d.get('PathOnHost')!='/dev/kvm'
                                              or d.get('PathInContainer')!='/dev/kvm' for d in devices):
            raise ValueError('only /dev/kvm device mapping is allowed')
        if host.get('Privileged') or host.get('DeviceCgroupRules'):
            raise ValueError('privileged/device-cgroup access is unavailable')
        mounts=[str(m.get('Source','')) for m in container_inspect.get('Mounts',[])]
        if any(p=='/dev' or p.startswith('/dev/') for p in mounts):
            raise ValueError('device bind mounts are unavailable')
        if 'NVIDIA_VISIBLE_DEVICES=void' not in container_inspect.get('Config',{}).get('Env',[]):
            raise ValueError('explicit NVIDIA_VISIBLE_DEVICES=void required')
        from . import protocol
        from python.osworld_environment import OfficialDesktopAdapter
        self.desktop=OfficialDesktopAdapter(desktop)
    def reset(self, **kw):return self.desktop.reset(**kw)
    def step(self,*args,**kw):return self.desktop.step(*args,**kw)
    def evaluate(self):return self.desktop.evaluate()
    def close(self):return self.desktop.close()

